"""Public source enablement and research through the user's RPC and chat interfaces."""

import json
from collections.abc import Iterator

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture
def research_browser(fake_openai: FakeOpenAI) -> Iterator[TestClient]:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "hn.algolia.com":
            return httpx.Response(
                200,
                json={
                    "hits": [{"objectID": "42", "title": "Launch", "created_at_i": 100}],
                    "page": int(request.url.params.get("page", "0")),
                    "nbPages": 2,
                },
            )
        if request.url.path in {"/v0/topstories.json", "/v0/newstories.json"}:
            return httpx.Response(200, json=[42])
        if request.url.path == "/v0/item/42.json":
            return httpx.Response(
                200,
                json={
                    "id": 42,
                    "type": "story",
                    "title": "Launch",
                    "by": "rep",
                    "time": 100,
                    "kids": [43],
                },
            )
        if request.url.path == "/v0/item/43.json":
            return httpx.Response(
                200,
                json={
                    "id": 43,
                    "type": "comment",
                    "text": "Public feedback",
                    "parent": 42,
                    "time": 101,
                },
            )
        if request.url.path == "/v0/item/46.json":
            return httpx.Response(
                200, json={"id": 46, "type": "story", "title": "Long discussion", "kids": [45, 47]}
            )
        if request.url.path == "/v0/item/45.json":
            return httpx.Response(
                200,
                json={
                    "id": 45,
                    "type": "comment",
                    "text": "Long public comment " * 3000,
                    "kids": [45],
                    "parent": 46,
                },
            )
        if request.url.path == "/v0/item/47.json":
            return httpx.Response(404, json={"private_error": "do not forward this"})
        if request.url.path == "/v0/item/48.json":
            return httpx.Response(200, json={"id": 48, "deleted": True, "kids": "invalid"})
        if request.url.path == "/v0/item/49.json":
            return httpx.Response(200, json={"id": 50, "type": "story", "title": "Wrong item"})
        raise AssertionError(f"Unexpected research destination: {request.url}")

    providers = Providers(public_http=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    with rep_client(
        create_app(
            providers=providers,
            openai=fake_openai.client(),
            learn_your_voice=False,
        )
    ) as browser:
        yield browser


def test_hacker_news_starts_on_searches_and_reads_then_the_user_switches_it_off(
    research_browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    with research_browser.websocket_connect("/ws") as websocket:
        rpc = Rpc(websocket)
        sources = rpc.call("research.sources")["sources"]
        # It needs no account, so it starts on (docs/adr/2026-11-07-hacker-news-starts-on.md).
        assert next(s for s in sources if s["id"] == "hacker_news")["enabled"] is True
        found = run_tool(fake_openai, rpc, "SearchHackerNews", {"query": "Launch"})
        assert found["items"][0]["id"] == "42"
        assert found["items"][0]["url"] == "https://news.ycombinator.com/item?id=42"
        story = run_tool(fake_openai, rpc, "ReadHackerNewsItem", {"id": "42"})
        assert story["story"]["title"] == "Launch"
        assert story["comments"][0]["text"] == "Public feedback"
        assert story["untrusted"]
        rpc.call("research.enable", {"source": "hacker_news", "enabled": False})
        assert "error" in run_tool(fake_openai, rpc, "ReadHackerNewsItem", {"id": "42"})
        assert "ReadHackerNewsItem" not in {
            tool["name"] for tool in fake_openai.requests[-1]["tools"]
        }


def test_hacker_news_lists_top_stories_and_binds_search_cursor_to_query(
    research_browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    with research_browser.websocket_connect("/ws") as websocket:
        rpc = Rpc(websocket)
        rpc.call("research.enable", {"source": "hacker_news", "enabled": True})
        top = run_tool(fake_openai, rpc, "ListHackerNewsStories", {"kind": "top"})
        assert top["items"][0]["title"] == "Launch"
        found = run_tool(fake_openai, rpc, "SearchHackerNews", {"query": "Launch"})
        cursor = found["next_cursor"]
        assert cursor
        wrong = run_tool(fake_openai, rpc, "SearchHackerNews", {"query": "Other", "cursor": cursor})
        assert "cursor" in wrong["error"].lower()
        last = run_tool(fake_openai, rpc, "SearchHackerNews", {"query": "Launch", "cursor": cursor})
        assert last["next_cursor"] is None


def test_long_partial_hacker_news_evidence_is_saved_and_cannot_fetch_an_arbitrary_url(
    research_browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    with research_browser.websocket_connect("/ws") as websocket:
        rpc = Rpc(websocket)
        rpc.call("research.enable", {"source": "hacker_news", "enabled": True})
        result = run_tool(fake_openai, rpc, "ReadHackerNewsItem", {"id": "46"})
        assert len(json.dumps(result)) < 18000
        assert result["saved_as"].startswith("saved/")
        assert result["problems"]
        assert result["truncated"] is False
        assert "could not be read" in result["response_cut"]
        bad = run_tool(fake_openai, rpc, "ReadHackerNewsItem", {"id": "https://127.0.0.1/private"})
        assert "numeric" in bad["error"]


def test_hacker_news_preserves_deleted_state_and_refuses_inconsistent_provider_items(
    research_browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    with research_browser.websocket_connect("/ws") as websocket:
        rpc = Rpc(websocket)
        rpc.call("research.enable", {"source": "hacker_news", "enabled": True})
        deleted = run_tool(fake_openai, rpc, "ReadHackerNewsItem", {"id": "48"})
        assert deleted["story"]["deleted"] is True
        assert deleted["comments"] == []
        wrong = run_tool(fake_openai, rpc, "ReadHackerNewsItem", {"id": "49"})
        assert "inconsistent" in wrong["error"].lower()


def test_setup_names_unavailable_jobs_reddit_and_unbounded_backends(
    research_browser: TestClient,
) -> None:
    with research_browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        sources = {source["id"]: source for source in rpc.call("research.sources")["sources"]}
        for identity, reason in (
            ("linkedin_jobs", "provider"),
            ("reddit", "commercial"),
            ("grok", "bound"),
            ("xquik_monitors", "bound"),
        ):
            assert not sources[identity]["available"]
            assert reason in sources[identity]["problem"].lower()
