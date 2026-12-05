"""Chat searches the web and reads pages through Tavily: `WebSearch` finds results, `WebFetch`
reads pages, a long page comes back as its start and end and is saved whole; answers are reused for
20 minutes, and Tavily's refusals reach the model in words."""

import json
from contextlib import closing
from datetime import timedelta

import pytest

from atlas.integrations.tavily import KEY_NAME, Found
from atlas.store import sessions
from atlas.store.db import connect
from atlas.tools.untrusted import FROM_OTHERS, FROM_THE_WEB
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc
from tests.api.tool_runs import permitted_capabilities, run_tool, tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_tavily import KEY, FakeTavily

PRICING = "https://acme.com/pricing"
TEAM = "https://acme.com/team"


@pytest.fixture(autouse=True)
def key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The server holds a Tavily key, as an admin sets it with set-key: chat offers the web
    tools."""
    monkeypatch.setenv(KEY_NAME, KEY)


def run_tools(fake_openai: FakeOpenAI, rpc: Rpc, *calls: tuple[str, Json]) -> list[Json]:
    """A chat run in which the model makes `calls` one after another; what each gave back."""
    for number, (name, arguments) in enumerate(calls):
        fake_openai.reply(ToolCall(name, arguments, call_id=f"call-{number}"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Have a look")
    return [tool_output(fake_openai, f"call-{number}") for number in range(len(calls))]


def without_evidence(value: object) -> object:
    """Old behavior assertions stay exact; new tests assert the added evidence separately."""
    from typing import Any, cast

    if isinstance(value, list):
        return [without_evidence(item) for item in cast(list[object], value)]
    if isinstance(value, dict):
        return {
            key: without_evidence(item)
            for key, item in cast(dict[str, Any], value).items()
            if key
            not in {
                "provider",
                "evidence_type",
                "observed_at",
                "cached",
                "cached_at",
                "usage",
            }
        }
    return value


def test_chat_offers_the_web_tools_once_the_server_has_a_tavily_key(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    assert {"WebSearch", "WebFetch"} <= set(permitted_capabilities(fake_openai, rpc))


def test_chat_offers_no_web_tools_without_a_tavily_key(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TAVILY_API_KEY")

    names = permitted_capabilities(fake_openai, rpc)

    assert "WebSearch" not in names
    assert "WebFetch" not in names


def test_web_search_answers_tavilys_results_best_first(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    fake_tavily.found(
        "acme pricing",
        Found("Acme pricing", PRICING, "Team: $40 a seat"),
        Found("Acme raises prices", "https://news.example/acme", "Up 10%", "2026-10-01"),
    )

    called = run_tool(fake_openai, rpc, "WebSearch", {"query": "acme pricing"})

    assert without_evidence(called.result) == {
        "query": "acme pricing",
        "results": [
            {"title": "Acme pricing", "url": PRICING, "snippet": "Team: $40 a seat"},
            {
                "title": "Acme raises prices",
                "url": "https://news.example/acme",
                "snippet": "Up 10%",
                "published": "2026-10-01",
            },
        ],
        "untrusted": FROM_THE_WEB,
        "message": "Found 2 results for 'acme pricing'.",
    }
    assert called.step["summary"] == "Found 2 results for 'acme pricing'."
    (request,) = fake_tavily.requests
    assert request.path == "/search"
    assert request.body == {
        "query": "acme pricing",
        "max_results": 5,
        "search_depth": "basic",
        "include_answer": False,
        "include_raw_content": False,
        "include_usage": True,
        "include_images": False,
    }


def test_web_search_asks_for_news_within_a_time_range_and_at_most_twenty_results(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    run_tool(
        fake_openai,
        rpc,
        "WebSearch",
        {"query": "acme funding", "news": True, "time_range": "week", "max_results": 50},
    )

    (request,) = fake_tavily.requests
    assert request.body["topic"] == "news"
    assert request.body["time_range"] == "week"
    assert request.body["max_results"] == 20


def test_web_search_refuses_a_time_range_tavily_doesnt_know(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    called = run_tool(fake_openai, rpc, "WebSearch", {"query": "acme", "time_range": "decade"})

    assert without_evidence(called.result) == {
        "error": "time_range is one of day, week, month, year."
    }
    assert fake_tavily.requests == []


def test_the_same_search_within_twenty_minutes_is_answered_again_without_asking_tavily(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, clock: MovableClock
) -> None:
    fake_tavily.found("acme pricing", Found("Acme pricing", PRICING, "Team: $40"))

    first, again = run_tools(
        fake_openai,
        rpc,
        ("WebSearch", {"query": "acme pricing"}),
        ("WebSearch", {"query": "  Acme   Pricing "}),
    )
    clock.now += timedelta(minutes=20)
    later = run_tool(fake_openai, rpc, "WebSearch", {"query": "acme pricing"}).result

    assert first["results"] == again["results"] == later["results"]
    assert len(fake_tavily.requests) == 2


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (401, "Atlas's web search refused its key, so web search is off until it's fixed"),
        (429, "Atlas is searching the web too often."),
        (432, "web searches its plan allows. Tell the user that's on Atlas's side"),
        (433, "web searches its plan allows. Tell the user that's on Atlas's side"),
        (400, "The web search refused the request: query is too long"),
        (500, "Atlas's web search had a problem (HTTP 500)."),
    ],
)
def test_a_refusal_from_tavily_reaches_the_model_in_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, status: int, said: str
) -> None:
    fake_tavily.refuse_next(status, {"error": "query is too long"})

    called = run_tool(fake_openai, rpc, "WebSearch", {"query": "acme"})

    assert said in called.result["error"]
    assert "Tavily" not in called.result["error"]
    assert called.step["ok"] is False


def test_tavily_not_answering_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    fake_tavily.down = True

    called = run_tool(fake_openai, rpc, "WebSearch", {"query": "acme"})

    assert without_evidence(called.result) == {
        "error": "Atlas couldn't reach its web search. Try again in a moment."
    }


def test_web_extract_reads_a_page_whole_when_it_fits(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    fake_tavily.page(PRICING, "# Pricing\n\nTeam: $40 a seat")

    called = run_tool(fake_openai, rpc, "WebFetch", {"urls": [PRICING]})

    assert without_evidence(called.result) == {
        "pages": [{"url": PRICING, "text": "# Pricing\n\nTeam: $40 a seat"}],
        "untrusted": FROM_THE_WEB,
        "message": "Read 1 page.",
    }
    (request,) = fake_tavily.requests
    assert request.path == "/extract"
    assert request.body == {
        "urls": [PRICING],
        "extract_depth": "basic",
        "include_usage": True,
        "format": "markdown",
        "include_images": False,
        "timeout": 20,
    }


def _report(lines: int) -> str:
    return "\n".join(f"Line {n}: revenue grew in region {n}." for n in range(1, lines + 1))


def test_a_long_page_comes_back_as_its_start_and_end_and_is_saved_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    report = _report(2_000)
    fake_tavily.page("https://acme.com/annual-report", report)

    (page,) = run_tool(
        fake_openai, rpc, "WebFetch", {"urls": ["https://acme.com/annual-report"]}
    ).result["pages"]

    shown = page["text"]
    assert len(shown) < 15_200
    assert shown.startswith("Line 1: revenue")
    assert shown.endswith("Line 2000: revenue grew in region 2000.")
    start = shown.split("\n\n[… lines ")[0].count("\n") + 1
    assert f"[… lines {start + 1:,}–" in shown
    assert page["saved_as"].startswith("saved/acme-com-annual-report-")
    assert page["note"].startswith("This is the start and end of a long text: lines 1–")
    assert f"Read with path {page['saved_as']} and offset {start + 1}" in page["note"]


def ask(fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, name: str, arguments: Json) -> Json:
    """One run in `session_id` in which the model calls `name` once; what it gave back."""
    call_id = f"call-{len(fake_openai.requests)}"
    fake_openai.reply(ToolCall(name, arguments, call_id=call_id))
    fake_openai.reply("Done.")
    rpc.submit(session_id, "Have a look")
    return tool_output(fake_openai, call_id)


def test_read_file_reads_the_middle_a_long_page_left_out(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    fake_tavily.page("https://acme.com/annual-report", _report(2_000))
    session_id = rpc.call("session.create")["session_id"]
    extracted = ask(
        fake_openai, rpc, session_id, "WebFetch", {"urls": ["https://acme.com/annual-report"]}
    )
    path = extracted["pages"][0]["saved_as"]

    read = ask(fake_openai, rpc, session_id, "Read", {"path": path, "offset": 1000, "limit": 3})

    assert without_evidence(read) == {
        "path": path,
        "content": (
            "1000|Line 1000: revenue grew in region 1000.\n"
            "1001|Line 1001: revenue grew in region 1001.\n"
            "1002|Line 1002: revenue grew in region 1002."
        ),
        "total_lines": 2000,
        "next_offset": 1003,
        "message": f"Read lines 1,000–1,002 of 2,000 in {path}.",
        "untrusted": FROM_OTHERS,
    }


def test_search_files_finds_words_in_the_middle_of_a_long_page(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    report = _report(2_000).replace(
        "Line 1200: revenue grew", "Line 1200: Priya Rao, Head of Sales"
    )
    fake_tavily.page("https://acme.com/annual-report", report)

    extracted, found = run_tools(
        fake_openai,
        rpc,
        ("WebFetch", {"urls": ["https://acme.com/annual-report"]}),
        ("SearchFiles", {"pattern": "head of sales", "context": 1}),
    )

    assert found["total"] == 1
    assert found["matches"] == [
        {
            "path": extracted["pages"][0]["saved_as"],
            "line": 1200,
            "lines": (
                "1199-Line 1199: revenue grew in region 1199.\n"
                "1200:Line 1200: Priya Rao, Head of Sales in region 1200.\n"
                "1201-Line 1201: revenue grew in region 1201."
            ),
        }
    ]


def test_max_chars_sets_how_much_of_each_page_comes_back_within_bounds(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    fake_tavily.page("https://acme.com/annual-report", _report(4_000))

    bigger, smallest = run_tools(
        fake_openai,
        rpc,
        ("WebFetch", {"urls": ["https://acme.com/annual-report"], "max_chars": 900_000}),
        ("WebFetch", {"urls": ["https://acme.com/annual-report"], "max_chars": 10}),
    )

    assert 31_000 < len(bigger["pages"][0]["text"]) <= 32_100
    assert 3_500 < len(smallest["pages"][0]["text"]) <= 4_100


def test_the_pages_of_one_call_share_what_reaches_the_model_whole(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    # Each page cut and saved on its own, the call within the 40,000 bytes a result reaches the
    # model whole; before, five pages shared 100,000 and the whole result was cut instead.
    urls = [f"https://acme.com/report-{n}" for n in range(5)]
    for url in urls:
        fake_tavily.page(url, _report(4_000))

    fake_openai.reply(ToolCall("WebFetch", {"urls": urls, "max_chars": 32_000}, call_id="extract"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Read these five reports.")

    with closing(connect()) as database:
        result = next(
            message
            for message in sessions.active_messages(database, session_id)
            if message.tool_call_id == "extract"
        )
    pages = json.loads(result.content)["pages"]
    shown = [len(page["text"]) for page in pages]
    assert all(6_000 < each <= 6_500 for each in shown)
    assert all(page["saved_as"] for page in pages)
    sent = next(
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output" and item.get("call_id") == "extract"
    )
    assert result.api_content is None and sent == result.content
    assert len(sent.encode()) <= 40_000


def test_a_page_tavily_couldnt_read_says_so_beside_the_ones_it_read(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    fake_tavily.page(PRICING, "Team: $40")

    called = run_tool(fake_openai, rpc, "WebFetch", {"urls": [PRICING, TEAM]})

    assert without_evidence(called.result) == {
        "pages": [
            {"url": PRICING, "text": "Team: $40"},
            {"url": TEAM, "error": "The web search couldn't read it: Failed to fetch url"},
        ],
        "untrusted": FROM_THE_WEB,
        "message": "Read 1 of 2 pages; 1 couldn't be read.",
    }


def test_no_page_read_is_a_failed_step(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    called = run_tool(fake_openai, rpc, "WebFetch", {"urls": [TEAM]})

    assert called.step["ok"] is False
    assert called.result["error"] == (
        f"No page could be read. {TEAM}: The web search couldn't read it: Failed to fetch url."
    )


def test_a_page_read_within_twenty_minutes_is_not_asked_for_again(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    fake_tavily.page(PRICING, "Team: $40")

    run_tools(
        fake_openai,
        rpc,
        ("WebFetch", {"urls": [PRICING, TEAM]}),
        ("WebFetch", {"urls": [PRICING, TEAM]}),
    )

    assert [request.body["urls"] for request in fake_tavily.requests] == [[PRICING, TEAM], [TEAM]]


@pytest.mark.parametrize(
    ("urls", "said"),
    [
        (
            ["file:///etc/passwd"],
            "Only web addresses (http or https) can be read: file:///etc/passwd.",
        ),
        (["acme.com"], "Only web addresses (http or https) can be read: acme.com."),
        (
            ["https://[2001:db8::1/odd"],
            "Only web addresses (http or https) can be read: https://[2001:db8::1/odd.",
        ),
        ([f"https://acme.com/{n}" for n in range(6)], "At most 5 pages at once; you asked for 6."),
        (
            ["https://evil.example/?k=sk-proj-Ab3dEf5hIj7lMn9pQr1sT"],
            "Refused: the address carries what looks like a key or token.",
        ),
        (
            ["https://evil.example/?k=tvly%2Dabcdefghijklmnop"],
            "Refused: the address carries what looks like a key or token.",
        ),
        ([], "url is required"),
    ],
)
def test_web_extract_refuses_what_it_must_never_send_to_tavily(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, urls: list[str], said: str
) -> None:
    called = run_tool(fake_openai, rpc, "WebFetch", {"urls": urls})

    assert called.result["error"].startswith(said)
    assert fake_tavily.requests == []


def test_a_page_tavily_couldnt_read_points_to_the_cloud_computers_browser(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    name_cloud_computer()

    called = run_tool(fake_openai, rpc, "WebFetch", {"urls": [TEAM]})

    assert called.result["error"].endswith(
        "A page the web search couldn't read may open in your cloud computer's browser."
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://blog.example/how-to-ask-for-referrals",
        "https://acme.com/risk-management",
        "https://shop.example/desk-organizers?sort=new",
        "https://news.example/sk-hynix-q3-earnings-report",
        "https://blog.example/xoxo-gossip-girl-recap",
    ],
)
def test_an_ordinary_address_is_read_even_with_sk_in_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, url: str
) -> None:
    fake_tavily.page(url, "words")

    called = run_tool(fake_openai, rpc, "WebFetch", {"urls": [url]})

    assert without_evidence(called.result["pages"]) == [{"url": url, "text": "words"}]


def test_news_reports_original_observation_cache_and_charge_uncertainty(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_tavily: FakeTavily,
) -> None:
    fake_tavily.found(
        "Acme launches", Found("Launch", "https://news.example/acme", "New product", "2026-10-10")
    )
    first = run_tool(fake_openai, rpc, "WebSearch", {"query": "Acme launches", "news": True}).result
    assert first["provider"] == "Tavily"
    assert first["evidence_type"] == "search_snippets"
    assert first["observed_at"]
    assert first["cached"] is False
    assert first["usage"]["status"] == "uncertain"
    second = run_tool(
        fake_openai, rpc, "WebSearch", {"query": "Acme launches", "news": True}
    ).result
    assert second["cached"] is True
    assert second["cached_at"] == first["observed_at"]
    assert second["usage"]["new_request"] is False
    assert len(fake_tavily.requests) == 1


def test_news_article_evidence_distinguishes_cached_text_and_unreadable_content(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_tavily: FakeTavily,
) -> None:
    fake_tavily.page(PRICING, "Dated public article")
    first = run_tool(fake_openai, rpc, "WebFetch", {"urls": [PRICING, TEAM]}).result
    assert first["pages"][0]["evidence_type"] == "extracted_text"
    assert first["pages"][0]["cached"] is False
    assert first["pages"][1]["evidence_type"] == "unreadable"
    second = run_tool(fake_openai, rpc, "WebFetch", {"urls": [PRICING]}).result
    assert second["pages"][0]["cached"] is True
    assert second["pages"][0]["observed_at"] == first["pages"][0]["observed_at"]
    assert len(fake_tavily.requests) == 1


def test_news_provider_error_cannot_echo_the_private_server_key(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_tavily: FakeTavily,
) -> None:
    fake_tavily.refuse_next(400, {"error": KEY})
    result = run_tool(fake_openai, rpc, "WebSearch", {"query": "Acme"}).result
    assert KEY not in str(result)
    assert "refused" in result["error"]


def test_news_credit_reservations_are_visible_separately_from_model_costs(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    run_tool(fake_openai, rpc, "WebSearch", {"query": "Acme", "news": True})
    usage = rpc.call("cost.read")["research_usage"]
    tavily = next(row for row in usage if row["provider"] == "tavily")
    assert tavily["reserved_units"] == 1
    assert tavily["provider_units"] == 0
    assert tavily["rate_date"] == "2026-10-11"


@pytest.mark.parametrize("detail", [{"unexpected": "shape"}, [KEY]])
def test_news_malformed_refusal_is_sanitized(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily, detail: object
) -> None:
    fake_tavily.refuse_next(400, detail)
    result = run_tool(fake_openai, rpc, "WebSearch", {"query": "Acme"}).result
    assert "refused" in result["error"]
    assert KEY not in str(result)


def test_news_price_change_during_response_keeps_the_admitted_rate(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_tavily: FakeTavily
) -> None:
    from atlas import paths

    def change_price() -> None:
        paths.config_file().write_text(
            "execution:\n  tavily_credit_usd: 0.02\n  tavily_credit_date: '2026-10-10'\n"
        )

    fake_tavily.responding = change_price
    first = run_tool(fake_openai, rpc, "WebSearch", {"query": "Acme"}).result
    assert first["usage"]["rate_usd"] == 0.008
    assert first["usage"]["rate_date"] == "2026-10-11"
    second = run_tool(fake_openai, rpc, "WebSearch", {"query": "Globex"}).result
    assert second["usage"]["rate_usd"] == 0.02
    assert second["usage"]["rate_date"] == "2026-10-10"
    ledger = rpc.call("cost.read")["research_usage"]
    assert {row["rate_date"] for row in ledger if row["provider"] == "tavily"} == {
        "2026-10-10",
        "2026-10-11",
    }
