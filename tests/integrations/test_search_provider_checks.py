"""A key's Test in Settings › Search: one free or cheapest request each provider documents, and
what it found in words the user reads, never the key itself. The answers are recorded in the
shape each provider's documentation gives."""

import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from atlas.integrations import search_providers
from atlas.web_providers import PROVIDERS, ProviderId

KEY = "users-own-key-0123456789"
NOW = datetime(2026, 12, 7, 12, tzinfo=UTC)
# Each provider's answer to a key it doesn't know, as its documentation gives it.
REFUSED: dict[ProviderId, httpx.Response] = {
    "tavily": httpx.Response(
        401, json={"detail": {"error": "Unauthorized: missing or invalid API key."}}
    ),
    "perplexity": httpx.Response(
        401, json={"error": {"message": "Invalid API key", "type": "invalid_api_key", "code": 401}}
    ),
    "exa": httpx.Response(401, json={"requestId": "r", "error": "Invalid API key", "tag": "x"}),
    "brave": httpx.Response(
        422,
        json={
            "type": "ErrorResponse",
            "error": {"code": "SUBSCRIPTION_TOKEN_INVALID", "status": 422, "detail": "invalid"},
        },
    ),
    "firecrawl": httpx.Response(401, json={"success": False, "error": "Unauthorized"}),
}
# What a working key's Test asks of each provider.
ASKS: dict[ProviderId, str] = {
    "tavily": "GET api.tavily.com/usage",
    "perplexity": "POST api.perplexity.ai/search",
    "exa": "POST api.exa.ai/search",
    "brave": "GET api.search.brave.com/res/v1/web/search",
    "firecrawl": "GET api.firecrawl.dev/v2/team/credit-usage",
}


def _check(
    provider: ProviderId, answer: httpx.Response, monkeypatch: pytest.MonkeyPatch
) -> tuple[search_providers.Checked, list[httpx.Request]]:
    asked: list[httpx.Request] = []

    def serve(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return answer

    monkeypatch.setattr(search_providers, "transport", lambda: httpx.MockTransport(serve))
    return asyncio.run(search_providers.check(PROVIDERS[provider], KEY, now=NOW)), asked


@pytest.mark.parametrize("provider", list(REFUSED))
def test_a_key_the_provider_refuses_says_so_and_where_to_get_one(
    provider: ProviderId, monkeypatch: pytest.MonkeyPatch
) -> None:
    checked, _ = _check(provider, REFUSED[provider], monkeypatch)

    name, page = PROVIDERS[provider].name, PROVIDERS[provider].key_page
    assert not checked.works
    assert checked.words == f"{name} refused this key. Copy it again from {page}."
    assert KEY not in checked.words


@pytest.mark.parametrize("provider", list(ASKS))
def test_a_working_key_says_how_fast_the_provider_answered(
    provider: ProviderId, monkeypatch: pytest.MonkeyPatch
) -> None:
    answer = httpx.Response(200, json={"results": [], "web": {"results": []}, "data": {}})

    checked, asked = _check(provider, answer, monkeypatch)

    assert checked.works
    assert checked.words.startswith(f"{PROVIDERS[provider].name} answered in ")
    assert [f"{r.method} {r.url.host}{r.url.path}" for r in asked] == [ASKS[provider]]


def test_a_key_with_no_credits_left_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    checked, _ = _check("exa", httpx.Response(402, json={"error": "No credits"}), monkeypatch)

    assert not checked.works
    assert checked.words == "Exa took this key, but it has no credits left."


def test_a_provider_that_cant_be_reached_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    monkeypatch.setattr(search_providers, "transport", lambda: httpx.MockTransport(down))

    checked = asyncio.run(search_providers.check(PROVIDERS["brave"], KEY, now=NOW))

    assert not checked.works
    assert checked.words == (
        "Brave Search couldn't be checked: Atlas couldn't reach Brave Search. Try again in a"
        " moment."
    )


def test_byok_search_caches_repeated_queries_and_bypasses_when_fresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = 0

    def serve(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={"results": [{"title": "A", "url": "https://a.test", "text": "body"}]},
        )

    monkeypatch.setattr(search_providers, "transport", lambda: httpx.MockTransport(serve))
    search_providers._SEARCH_CACHE.clear()
    first = asyncio.run(
        search_providers.search(PROVIDERS["exa"], KEY, "atlas", limit=3, time_range=None, now=NOW)
    )
    second = asyncio.run(
        search_providers.search(PROVIDERS["exa"], KEY, "atlas", limit=3, time_range=None, now=NOW)
    )
    refreshed = asyncio.run(
        search_providers.search(
            PROVIDERS["exa"], KEY, "atlas", limit=3, time_range=None, now=NOW, fresh=True
        )
    )

    assert calls == 2
    assert first.results == second.results == refreshed.results


def test_exa_read_matches_trailing_slash_differences(monkeypatch: pytest.MonkeyPatch) -> None:
    def serve(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"results": [{"url": "https://example.com/", "text": "Matched content"}]},
        )

    monkeypatch.setattr(search_providers, "transport", lambda: httpx.MockTransport(serve))
    search_providers._PAGE_CACHE.clear()
    [page] = asyncio.run(
        search_providers.read(PROVIDERS["exa"], KEY, ["https://example.com"], now=NOW)
    )

    assert page.text == "Matched content"
    assert page.error is None
