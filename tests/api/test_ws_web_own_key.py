"""A self-hosted Atlas whose user picked a cloud search in Settings › Search and gave it their own
key searches there, and reads pages there when the provider reads pages, else with a plain request
first; Atlas's Chrome hears nothing unless the key fails or a page needs a browser. Each provider's
answers here are recorded in the shape its documentation gives (not checked against the live
service)."""

import json
from typing import Any

import httpx
import pytest

from atlas import paths, web_providers
from atlas.integrations import search_providers
from tests.api.cloud_computers import name_atlas_chrome
from tests.api.rpc import Rpc
from tests.api.test_ws_web_in_the_browser import FOUND
from tests.api.test_ws_web_plain_pages import ARTICLE, PlainWeb
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

KEY = "users-own-key-0123456789"
NEWS = "https://www.anthropic.com/news"
PAGE = "# Newsroom\n\nProduct updates, research and announcements from Anthropic."

# Each provider's search and page-read answers, by the path it is asked at.
RECORDED: dict[str, dict[str, Any]] = {
    "api.tavily.com/search": {
        "results": [{"title": "Newsroom", "url": NEWS, "content": "From Anthropic."}],
        "usage": {"credits": 1},
    },
    "api.tavily.com/extract": {
        "results": [{"url": NEWS, "raw_content": PAGE}],
        "failed_results": [],
        "usage": {"credits": 1},
    },
    "api.tavily.com/usage": {"key": {"usage": 3, "limit": 1000}},
    "api.perplexity.ai/search": {
        "results": [
            {"title": "Newsroom", "url": NEWS, "snippet": "From Anthropic.", "date": "2026-12-01"}
        ]
    },
    "api.exa.ai/search": {
        "requestId": "r1",
        "results": [
            {
                "id": NEWS,
                "title": "Newsroom",
                "url": NEWS,
                "publishedDate": "2026-12-01T00:00:00.000Z",
                "text": "From Anthropic.",
            }
        ],
    },
    "api.exa.ai/contents": {
        "requestId": "r2",
        "results": [{"id": NEWS, "url": NEWS, "text": PAGE}],
        "statuses": [{"id": NEWS, "status": "success"}],
    },
    "api.search.brave.com/res/v1/web/search": {
        "type": "search",
        "web": {
            "results": [
                {
                    "title": "Newsroom",
                    "url": NEWS,
                    "description": "<strong>From</strong> Anthropic.",
                    "page_age": "2026-12-01T00:00:00",
                }
            ]
        },
    },
    "api.firecrawl.dev/v2/search": {
        "success": True,
        "data": {"web": [{"title": "Newsroom", "url": NEWS, "description": "From Anthropic."}]},
        "creditsUsed": 2,
    },
    "api.firecrawl.dev/v2/scrape": {
        "success": True,
        "data": {"markdown": PAGE, "metadata": {"sourceURL": NEWS, "statusCode": 200}},
    },
    "api.firecrawl.dev/v2/team/credit-usage": {
        "success": True,
        "data": {"remainingCredits": 990, "planCredits": 1000},
    },
}
# How each provider is handed the key.
HEADER = {
    "tavily": ("authorization", f"Bearer {KEY}"),
    "perplexity": ("authorization", f"Bearer {KEY}"),
    "exa": ("x-api-key", KEY),
    "brave": ("x-subscription-token", KEY),
    "firecrawl": ("authorization", f"Bearer {KEY}"),
}


class Providers:
    """The cloud providers as the engine reaches them: each answers as recorded, or with
    `refusing`'s status for every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.refusing: int | None = None

    def serve(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.refusing is not None:
            return httpx.Response(self.refusing, json={"error": "Invalid API key"})
        recorded = RECORDED.get(f"{request.url.host}{request.url.path}")
        return httpx.Response(200, json=recorded) if recorded else httpx.Response(404)

    def paths(self) -> list[str]:
        return [f"{r.url.host}{r.url.path}" for r in self.requests]


@pytest.fixture(autouse=True)
def atlas_chrome() -> None:
    name_atlas_chrome()


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch) -> Providers:
    served = Providers()
    monkeypatch.setattr(search_providers, "transport", lambda: httpx.MockTransport(served.serve))
    return served


@pytest.fixture
def plain_web(monkeypatch: pytest.MonkeyPatch) -> PlainWeb:
    from atlas.integrations import plain_pages

    web = PlainWeb()
    monkeypatch.setattr(plain_pages, "transport", lambda: httpx.MockTransport(web.serve))
    return web


def _pick(provider: web_providers.ProviderId, monkeypatch: pytest.MonkeyPatch) -> None:
    web_providers.choose(provider)
    key_name = web_providers.PROVIDERS[provider].key_name
    assert key_name is not None
    monkeypatch.setenv(key_name, KEY)


@pytest.mark.parametrize("provider", ["tavily", "perplexity", "exa", "brave", "firecrawl"])
def test_a_search_goes_to_the_picked_provider_on_the_users_key(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    providers: Providers,
    monkeypatch: pytest.MonkeyPatch,
    provider: web_providers.ProviderId,
) -> None:
    _pick(provider, monkeypatch)

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "anthropic news"})

    [result] = called.result["results"]
    assert (result["url"], result["snippet"]) == (NEWS, "From Anthropic.")
    assert called.result["provider"] == web_providers.PROVIDERS[provider].name
    [asked] = providers.requests
    header, value = HEADER[provider]
    assert asked.headers[header] == value
    assert "anthropic news" in (asked.url.params.get("q") or json.loads(asked.content)["query"])
    assert fake_cloud_computer.requests == []


@pytest.mark.parametrize("provider", ["tavily", "exa", "firecrawl"])
def test_a_provider_that_reads_pages_reads_them_and_neither_the_web_nor_the_browser_is_asked(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    providers: Providers,
    plain_web: PlainWeb,
    monkeypatch: pytest.MonkeyPatch,
    provider: web_providers.ProviderId,
) -> None:
    _pick(provider, monkeypatch)

    called = run_tool(fake_openai, rpc, "WebFetch", {"url": NEWS})

    [page] = called.result["pages"]
    assert page["text"] == PAGE
    assert page["provider"] == web_providers.PROVIDERS[provider].name
    assert plain_web.requests == []
    assert fake_cloud_computer.requests == []


def test_a_search_only_provider_leaves_pages_to_a_plain_request(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    providers: Providers,
    plain_web: PlainWeb,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _pick("brave", monkeypatch)
    plain_web.page(NEWS, ARTICLE)

    called = run_tool(fake_openai, rpc, "WebFetch", {"url": NEWS})

    [page] = called.result["pages"]
    assert page["provider"] == "a plain web request"
    assert providers.requests == []
    assert fake_cloud_computer.requests == []


def test_a_page_the_provider_cant_read_is_read_plainly_instead(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    providers: Providers,
    plain_web: PlainWeb,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _pick("exa", monkeypatch)
    pricing = "https://acme.test/pricing"
    plain_web.page(pricing, ARTICLE)

    called = run_tool(fake_openai, rpc, "WebFetch", {"urls": [NEWS, pricing]})

    assert [page["provider"] for page in called.result["pages"]] == ["Exa", "a plain web request"]


def test_a_refused_key_says_so_in_the_users_words_and_the_free_search_answers(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    providers: Providers,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _pick("exa", monkeypatch)
    providers.refusing = 401
    fake_cloud_computer.page(
        "https://html.duckduckgo.com/html/?q=anthropic+news", title="DuckDuckGo", snapshot="r"
    )
    fake_cloud_computer.action_results["/browser/find"] = {"text": FOUND}

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "anthropic news"})

    assert called.result["results"][0]["url"] == NEWS
    assert "Exa refused the user's key" in called.result["message"]
    assert "Settings › Search" in called.result["message"]
    assert "Atlas's server" not in called.result["message"]


def test_a_key_given_since_the_engine_started_is_used_from_the_key_file(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    providers: Providers,
) -> None:
    web_providers.choose("brave")
    paths.key_file().write_text(f"BRAVE_SEARCH_API_KEY={KEY}\n")

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "anthropic news"})

    assert called.result["provider"] == "Brave Search"
    assert fake_cloud_computer.requests == []


def test_a_picked_provider_with_no_key_searches_the_free_way(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    providers: Providers,
) -> None:
    web_providers.choose("exa")
    fake_cloud_computer.page(
        "https://html.duckduckgo.com/html/?q=anthropic+news", title="DuckDuckGo", snapshot="r"
    )
    fake_cloud_computer.action_results["/browser/find"] = {"text": FOUND}

    called = run_tool(fake_openai, rpc, "WebSearch", {"search_term": "anthropic news"})

    assert called.result["results"][0]["url"] == NEWS
    assert providers.requests == []
