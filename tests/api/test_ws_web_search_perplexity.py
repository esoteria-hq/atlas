"""With a Perplexity key on the server, WebSearch's results come from Perplexity's Search API, fast
type, trimmed to what Tavily's were; a search for pictures still goes to Tavily, and each
Perplexity search is charged as Perplexity's web search
(docs/adr/2026-11-25-web-search-comes-from-perplexity-pages-and-pictures-from-tavily.md)."""

import re
from contextlib import closing

import pytest

from atlas.integrations.tavily import KEY_NAME, Found, FoundPicture, WebError
from atlas.store.db import connect
from atlas.tools.untrusted import FROM_THE_WEB
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_perplexity import FakePerplexity
from tests.fakes.fake_tavily import KEY, FakeTavily

PRICING = "https://acme.com/pricing"


@pytest.fixture(autouse=True)
def key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server holds a Tavily key, so chat offers the web tools."""
    monkeypatch.setenv(KEY_NAME, KEY)


@pytest.fixture
def fake_tavily(fake_perplexity: FakePerplexity) -> FakeTavily:
    """Tavily with Perplexity's search beside it, as on a server holding both keys."""
    return FakeTavily(searcher=fake_perplexity.searcher())


def test_web_search_answers_perplexitys_fast_results_best_first(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, fake_perplexity: FakePerplexity
) -> None:
    fake_perplexity.found(
        "acme pricing",
        Found("Acme pricing", PRICING, "Team: $40 a seat"),
        Found("Acme raises prices", "https://news.example/acme", "Up 10%", "2026-11-20"),
    )

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "acme pricing"})

    assert called.result["results"] == [
        {"title": "Acme pricing", "url": PRICING, "snippet": "Team: $40 a seat"},
        {
            "title": "Acme raises prices",
            "url": "https://news.example/acme",
            "snippet": "Up 10%",
            "published": "2026-11-20",
        },
    ]
    assert called.result["provider"] == "Perplexity"
    assert called.result["untrusted"] == FROM_THE_WEB
    assert called.step["summary"] == "Found 2 results for 'acme pricing'."
    (request,) = fake_perplexity.asked("POST", "/search")
    assert request.body == {"query": "acme pricing", "max_results": 5, "search_type": "fast"}
    assert fake_tavily.requests == []


def test_a_time_range_becomes_perplexitys_recency_filter_and_news_adds_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    run_tool(
        fake_openai,
        rpc,
        "WebSearch",
        {"search_term": "acme funding", "news": True, "time_range": "week", "max_results": 50},
    )

    (request,) = fake_perplexity.asked("POST", "/search")
    assert request.body == {
        "query": "acme funding",
        "max_results": 20,
        "search_type": "fast",
        "search_recency_filter": "week",
    }


def test_a_long_passage_comes_back_cut_at_a_word_to_1500_characters(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    passage = " ".join(f"Acme's revenue grew in quarter {n}." for n in range(300))
    fake_perplexity.found("acme revenue", Found("Acme results", PRICING, passage))

    (result,) = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "acme revenue"}).result[
        "results"
    ]

    snippet = result["snippet"]
    assert len(snippet) <= 1_500
    assert len(snippet) > 1_400
    assert snippet.endswith("…")
    kept = snippet.removesuffix("…")
    assert passage.startswith(kept)
    assert re.match(r"\s", passage[len(kept)])


def test_a_search_for_pictures_still_goes_to_tavily(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, fake_perplexity: FakePerplexity
) -> None:
    fake_tavily.found("golden gate", Found("The bridge", "https://sf.example/gg", "Orange"))
    fake_tavily.pictures(
        "golden gate", FoundPicture("https://img.example/gg.jpg", "The bridge at dusk", None)
    )

    called = run_tool(
        fake_openai, rpc, "WebSearch", {"search_term": "golden gate", "images": True}
    ).result

    assert called["results"] == [
        {"title": "The bridge", "url": "https://sf.example/gg", "snippet": "Orange"}
    ]
    assert called["images"] == [
        {"url": "https://img.example/gg.jpg", "description": "The bridge at dusk"}
    ]
    assert called["provider"] == "Tavily"
    assert fake_perplexity.asked("POST", "/search") == []


def test_the_same_search_within_twenty_minutes_is_not_asked_of_perplexity_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    fake_perplexity.found("acme pricing", Found("Acme pricing", PRICING, "Team: $40"))

    first = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "acme pricing"}).result
    again = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "Acme  pricing"}).result

    assert again["results"] == first["results"]
    assert again["cached"] is True
    assert len(fake_perplexity.asked("POST", "/search")) == 1


@pytest.mark.parametrize("status", [401, 402, 429, 400, 500])
def test_a_search_perplexity_refuses_is_answered_by_tavily(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_tavily: FakeTavily,
    fake_perplexity: FakePerplexity,
    status: int,
) -> None:
    fake_tavily.found("acme pricing", Found("Acme pricing", PRICING, "Team: $40 a seat"))
    fake_perplexity.refuse_next(status, "invalid_request")

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "acme pricing"})

    assert called.result["results"] == [
        {"title": "Acme pricing", "url": PRICING, "snippet": "Team: $40 a seat"}
    ]
    assert called.result["provider"] == "Tavily"
    assert [r.path for r in fake_tavily.requests] == ["/search"]


def test_a_search_both_refuse_reaches_the_model_in_tavilys_words(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_tavily: FakeTavily,
    fake_perplexity: FakePerplexity,
) -> None:
    fake_perplexity.refuse_next(402, "insufficient_quota")
    fake_tavily.refuse_next(432, "plan limit")

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "acme"})

    assert called.step["ok"] is False
    assert "Perplexity" not in called.result["error"]


def test_each_search_is_charged_as_perplexitys_web_search_and_a_refused_one_costs_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_perplexity: FakePerplexity
) -> None:
    run_tool(fake_openai, rpc, "WebSearch", {"search_term": "acme"})
    fake_perplexity.refuse_next(429, "rate_limit_exceeded")
    run_tool(fake_openai, rpc, "WebSearch", {"search_term": "globex"})

    (usage,) = [
        row for row in rpc.call("cost.read")["research_usage"] if row["provider"] == "perplexity"
    ]
    assert usage["provider_units"] == 1
    assert usage["reserved_units"] == 0
    assert usage["estimated_usd"] == pytest.approx(0.001)
    assert usage["rate_date"] == "2026-11-25"
    with closing(connect()) as database:
        charged = database.execute(
            "SELECT operation, provider_units FROM research_charges WHERE provider='perplexity'"
            " ORDER BY provider_units DESC"
        ).fetchall()
    assert [tuple(row) for row in charged] == [("web_search", 1), ("web_search", 0)]


@pytest.mark.anyio
@pytest.mark.parametrize(("status", "retryable"), [(429, True), (503, True), (400, False)])
async def test_a_refusal_worth_trying_again_says_so(
    fake_perplexity: FakePerplexity, status: int, retryable: bool
) -> None:
    searcher = fake_perplexity.searcher()
    fake_perplexity.refuse_next(status)

    with pytest.raises(WebError) as refused:
        await searcher.search("acme", limit=5)

    assert refused.value.retryable is retryable
    await searcher.aclose()
