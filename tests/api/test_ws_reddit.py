"""Official Reddit consent and public reads stay behind matching commercial access."""

from collections.abc import Generator
from contextlib import contextmanager
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.oauth import OAuthApp
from atlas.integrations.providers import Provider, Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_reddit_research import answer, configure


@contextmanager
def connected_reddit(
    fake_openai: FakeOpenAI, requests: list[httpx.Request]
) -> Generator[tuple[Rpc, dict[str, Any]]]:
    """A chat socket on an engine whose Reddit answers as `answer` does, and the rep's Reddit
    connection once they accept Reddit's consent."""
    configure()
    app = OAuthApp(
        "reddit",
        "Reddit",
        "approved-app",
        "private-client",
        "https://www.reddit.com/api/v1/authorize",
        "https://www.reddit.com/api/v1/access_token",
        ("identity", "read"),
    )
    with (
        rep_client(
            create_app(
                providers=Providers(
                    Provider(
                        app,
                        httpx.AsyncClient(
                            transport=httpx.MockTransport(lambda request: answer(request, requests))
                        ),
                    )
                ),
                openai=fake_openai.client(),
                learn_your_voice=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        consent: str = rpc.call("connection.start", {"provider": "reddit"})["url"]
        query = parse_qs(urlsplit(consent).query)
        assert query["duration"] == ["permanent"]
        assert query["scope"] == ["identity read"]
        assert "code_challenge" not in query
        assert (
            browser.get(
                "/oauth/callback", params={"state": query["state"][0], "code": "accepted"}
            ).status_code
            == 200
        )
        yield rpc, rpc.call("connection.list")["connections"][0]


def test_reddit_official_consent_and_public_discussion_are_contract_gated(
    fake_openai: FakeOpenAI,
) -> None:
    requests: list[httpx.Request] = []
    with connected_reddit(fake_openai, requests) as (rpc, connection):
        assert "private" not in str(connection)
        result = run_tool(
            fake_openai, rpc, "ReadRedditPost", {"id": "abc123", "connection": connection["id"]}
        )
        assert result["post"]["id"] == "t3_abc123"
        assert result["comments"][0]["deleted"] is True
        assert "text" not in result["comments"][0]
        assert result["truncated"] is True
        assert result["usage"]["status"] == "uncertain"
        assert "private-access" not in str(result)
        found = run_tool(
            fake_openai,
            rpc,
            "SearchReddit",
            {"query": "demo tools", "connection": connection["id"]},
        )
        assert [post["id"] for post in found["posts"]] == ["t3_abc123"]
        # In a chat each post is a headline card the model shows by its id.
        assert len(found["posts"][0]["card"]) == 5
        assert "list its id in SendToUser cards" in found["cards"]
        # And once Reddit is connected, the chat is sent the tools that find posts with every
        # request, not left to look them up.
        sent = {tool["name"] for tool in fake_openai.requests[-1]["tools"]}
        assert {"SearchReddit", "ListSubredditPosts"} <= sent
        assert found["left_out"] == 1
        assert found["next_cursor"]
        count = len(requests)
        paths.config_file().write_text(
            paths.config_file()
            .read_text()
            .replace("application_id: approved-app", "application_id: other-app")
        )
        denied = run_tool(
            fake_openai, rpc, "ReadRedditPost", {"id": "abc123", "connection": connection["id"]}
        )
        assert "commercial" in denied["error"].lower()
        assert len(requests) == count


def test_a_reddit_row_that_doesnt_hold_together_says_so_rather_than_being_left_out(
    fake_openai: FakeOpenAI,
) -> None:
    with connected_reddit(fake_openai, []) as (rpc, connection):
        found = run_tool(
            fake_openai,
            rpc,
            "SearchReddit",
            {"query": "garbled", "connection": connection["id"]},
        )

    assert found == {"error": "Reddit returned an inconsistent item identity."}
