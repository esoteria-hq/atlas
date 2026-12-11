"""Resolving private Notion, GitHub, and Slack link titles over the WebSocket RPC."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.slack_content import SlackChannel, SlackMember, SlackPost, SlackWorkspace

NOTION_PAGE_ID = "0123456789abcdef0123456789abcdef"
NOTION_UUID = "01234567-89ab-cdef-0123-456789abcdef"
NOTION_PEEK_ID = "abcdef0123456789abcdef0123456789"
NOTION_PEEK_UUID = "abcdef01-2345-6789-abcd-ef0123456789"


class FakeNotion:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.pages: dict[str, str] = {}
        self.status_by_page: dict[str, int] = {}

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == "/v1/oauth/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "notion-token",
                    "refresh_token": "notion-refresh",
                    "workspace_id": "ws-notion",
                    "workspace_name": "Acme",
                    "bot_id": "bot-1",
                    "owner": {
                        "type": "user",
                        "user": {
                            "id": "u-1",
                            "name": "Priya",
                            "person": {"email": "priya@acme.com"},
                        },
                    },
                },
            )
        if request.url.path.startswith("/v1/pages/"):
            page_id = request.url.path.removeprefix("/v1/pages/")
            if page_id in self.status_by_page:
                return httpx.Response(self.status_by_page[page_id], json={"code": "error"})
            if page_id in self.pages:
                return httpx.Response(
                    200,
                    json={
                        "id": page_id,
                        "properties": {
                            "title": {
                                "type": "title",
                                "title": [{"plain_text": self.pages[page_id]}],
                            }
                        },
                    },
                )
            return httpx.Response(404, json={"code": "object_not_found"})
        return httpx.Response(404, json={"code": "object_not_found"})

    def provider(self) -> Provider:
        return Provider(
            OAuthApp(
                "notion",
                "Notion",
                "client-id",
                "client-secret",
                "https://api.notion.com/v1/oauth/authorize",
                "https://api.notion.com/v1/oauth/token",
                ("Notion",),
            ),
            httpx.AsyncClient(transport=httpx.MockTransport(self.answer)),
        )


def _connect_oauth(client: Any, rpc: Rpc, provider: str, code: str) -> str:
    url = str(rpc.call("connection.start", {"provider": provider})["url"])
    state = dict(parse_qsl(urlsplit(url).query))["state"]
    response = client.get("/oauth/callback", params={"state": state, "code": code})
    assert response.status_code == 200, response.text
    conns = [c for c in rpc.call("connection.list")["connections"] if c["provider"] == provider]
    return str(conns[-1]["id"])


@contextmanager
def _connected_app(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    notion: FakeNotion | None = None,
    github: FakeGitHub | None = None,
    slack: FakeSlack | None = None,
) -> Generator[tuple[Any, Rpc]]:
    providers = [
        p
        for p in (
            notion.provider() if notion else None,
            github.provider() if github else None,
            slack.provider() if slack else None,
        )
        if p is not None
    ]
    app = create_app(
        openai=fake_openai.client(),
        providers=Providers(*providers),
        clock=clock,
        learn_your_voice=False,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        yield client, Rpc(socket)


def test_resolves_notion_github_and_slack_private_links(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    notion = FakeNotion()
    notion.pages[NOTION_UUID] = "Q4 Launch Plan"
    notion.pages[NOTION_PEEK_UUID] = "Customer Discovery Notes"
    github = FakeGitHub(clock)
    github.answers[("GET", "/repos/acme/other/issues/42")] = {"title": "Fix OAuth redirect"}
    github.answers[("GET", "/repos/acme/other/issues/99")] = {
        "title": "Add link title resolver",
        "pull_request": {},
    }
    slack = FakeSlack(clock)
    acme = SlackWorkspace("T1", "Acme", "acme")
    priya = SlackMember("U1", "priya@acme.com", real_name="Priya Rao", display_name="Priya")
    slack.accept_code("slack-code", acme, priya)
    content = slack.content(acme)
    content.add(
        priya,
        SlackChannel("C0ENG", "engineering", members=("U1",)),
        SlackPost("C0ENG", "U1", "1760000000.000100", "Shipped v2 to staging\nMore details"),
        SlackPost(
            "C0ENG",
            "U1",
            "1760000000.000200",
            "Smoke tests are green!",
            thread_ts="1760000000.000100",
        ),
        SlackPost("C0ENG", "U1", "1760000000.000300", ""),
    )

    with _connected_app(fake_openai, clock, notion, github, slack) as (client, rpc):
        _connect_oauth(client, rpc, "notion", "notion-code")
        _connect_oauth(client, rpc, "github", "github-code")
        _connect_oauth(client, rpc, "slack", "slack-code")

        thread_url = (
            "https://acme.slack.com/archives/C0ENG/p1760000000000200"
            "?thread_ts=1760000000.000100&cid=C0ENG"
        )
        urls = [
            f"https://www.notion.so/acme/Q4-Plan-{NOTION_PAGE_ID}",
            f"https://acme.notion.site/db-1111?v=2222&p={NOTION_PEEK_ID}",
            "https://github.com/acme/other/issues/42",
            "https://github.com/acme/other/pull/99",
            "https://acme.slack.com/archives/C0ENG",
            "https://acme.slack.com/archives/C0ENG/p1760000000000100",
            thread_url,
            "https://acme.slack.com/archives/C0ENG/p1760000000000300",
            "https://other-org.slack.com/archives/C0ENG/p1760000000000100",
        ]
        result = rpc.call("links.titles", {"urls": urls})

    by_url = {item["url"]: (item["title"], item["source"]) for item in result["titles"]}
    assert by_url == {
        f"https://www.notion.so/acme/Q4-Plan-{NOTION_PAGE_ID}": ("Q4 Launch Plan", "notion"),
        f"https://acme.notion.site/db-1111?v=2222&p={NOTION_PEEK_ID}": (
            "Customer Discovery Notes",
            "notion",
        ),
        "https://github.com/acme/other/issues/42": ("Fix OAuth redirect (#42)", "github"),
        "https://github.com/acme/other/pull/99": ("Add link title resolver (#99)", "github"),
        "https://acme.slack.com/archives/C0ENG": ("#engineering", "slack"),
        "https://acme.slack.com/archives/C0ENG/p1760000000000100": (
            "#engineering: Shipped v2 to staging",
            "slack",
        ),
        thread_url: (
            "#engineering: Smoke tests are green!",
            "slack",
        ),
        "https://acme.slack.com/archives/C0ENG/p1760000000000300": (
            "Message in #engineering",
            "slack",
        ),
    }


def test_github_respects_selected_repositories(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    github = FakeGitHub(clock)
    github.answers[("GET", "/repos/acme/other")] = {"id": 2, "full_name": "acme/other"}
    github.answers[("GET", "/repos/acme/other/issues/5")] = {"title": "Allowed issue"}
    github.answers[("GET", "/repos/acme/unselected")] = {"id": 999, "full_name": "acme/unselected"}
    github.answers[("GET", "/repos/acme/unselected/issues/6")] = {"title": "Hidden issue"}

    with _connected_app(fake_openai, clock, github=github) as (client, rpc):
        conn_id = _connect_oauth(client, rpc, "github", "github-code")
        rpc.call("github.select", {"connection_id": conn_id, "repository_ids": [2]})

        result = rpc.call(
            "links.titles",
            {
                "urls": [
                    "https://github.com/acme/other/issues/5",
                    "https://github.com/acme/unselected/issues/6",
                ]
            },
        )

    assert result["titles"] == [
        {
            "url": "https://github.com/acme/other/issues/5",
            "title": "Allowed issue (#5)",
            "source": "github",
        }
    ]


def test_skips_non_matching_and_unconnected_urls_without_network_calls(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    notion = FakeNotion()
    github = FakeGitHub(clock)
    slack = FakeSlack(clock)
    with _connected_app(fake_openai, clock, notion, github, slack) as (_client, rpc):
        result = rpc.call(
            "links.titles",
            {
                "urls": [
                    "https://example.com/blog/post",
                    "https://www.notion.so/pricing",
                    "https://github.com/acme/private",
                    "https://acme.slack.com/home",
                    f"https://www.notion.so/Page-{NOTION_PAGE_ID}",
                    "https://github.com/acme/other/issues/1",
                    "https://acme.slack.com/archives/C0ENG",
                ]
            },
        )

    assert result == {"titles": []}
    assert notion.requests == []
    assert github.requests == []
    assert slack.requests == []


@pytest.mark.parametrize("status", [401, 403, 404, 429])
def test_provider_errors_omit_url_without_marking_connection_broken(
    status: int, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    notion = FakeNotion()
    github = FakeGitHub(clock)
    slack = FakeSlack(clock)
    acme = SlackWorkspace("T1", "Acme", "acme")
    priya = SlackMember("U1", "priya@acme.com", real_name="Priya Rao", display_name="Priya")
    slack.accept_code("slack-code", acme, priya)

    with _connected_app(fake_openai, clock, notion=notion, github=github, slack=slack) as (
        client,
        rpc,
    ):
        _connect_oauth(client, rpc, "notion", "notion-code")
        _connect_oauth(client, rpc, "github", "github-code")
        _connect_oauth(client, rpc, "slack", "slack-code")
        before_blocked = {
            c["id"]: c.get("blocked_products") for c in rpc.call("connection.list")["connections"]
        }

        notion.status_by_page[NOTION_UUID] = status
        if status == 429:
            github.over_limit(1, status=429, retry_after=10)
            slack.busy("conversations.info", 1, retry_after=10)
        elif status == 401:
            github.fail_next(2, status=401)
            slack.refuse("U1", "invalid_auth")
        else:
            github.fail_next(1, status=status)
            slack.fail(
                "conversations.info", "channel_not_found" if status == 404 else "missing_scope"
            )

        result = rpc.call(
            "links.titles",
            {
                "urls": [
                    f"https://www.notion.so/Broken-{NOTION_PAGE_ID}",
                    "https://github.com/acme/other/issues/7",
                    "https://acme.slack.com/archives/C0ENG",
                ]
            },
        )
        connections = rpc.call("connection.list")["connections"]

    assert result == {"titles": []}
    assert all(c["state"] == "connected" for c in connections), connections
    assert {c["id"]: c.get("blocked_products") for c in connections} == before_blocked


def test_caches_successful_lookups_until_ttl_expires(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    notion = FakeNotion()
    notion.pages[NOTION_UUID] = "Original Title"
    url = f"https://www.notion.so/Page-{NOTION_PAGE_ID}"

    def page_reads() -> int:
        return sum(1 for r in notion.requests if r.url.path.startswith("/v1/pages/"))

    with _connected_app(fake_openai, clock, notion=notion) as (client, rpc):
        _connect_oauth(client, rpc, "notion", "notion-code")
        first = rpc.call("links.titles", {"urls": [url]})
        reads_after_first = page_reads()
        notion.pages[NOTION_UUID] = "Updated Title"

        cached = rpc.call("links.titles", {"urls": [url]})
        reads_after_cached = page_reads()

        clock.now += timedelta(minutes=6)
        refreshed = rpc.call("links.titles", {"urls": [url]})
        reads_after_refresh = page_reads()

    assert first["titles"][0]["title"] == "Original Title"
    assert cached["titles"][0]["title"] == "Original Title"
    assert reads_after_cached == reads_after_first == 1
    assert refreshed["titles"][0]["title"] == "Updated Title"
    assert reads_after_refresh == 2


def test_rejects_excessive_url_count_or_length(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    with _connected_app(fake_openai, clock) as (_client, rpc):
        with pytest.raises(RpcError):
            rpc.call("links.titles", {"urls": [f"https://example.com/{i}" for i in range(21)]})
        with pytest.raises(RpcError):
            rpc.call("links.titles", {"urls": ["https://example.com/" + "a" * 2048]})
