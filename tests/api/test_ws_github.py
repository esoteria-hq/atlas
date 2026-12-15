"""The user selects existing GitHub repositories through the public wire without tokens, and a
GitHub rate limit is waited out or said plainly."""

from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlsplit

import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.loop_passes import wait_out
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.tool_runs import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI


def test_github_connect_select_reconnect_and_remove(fake_openai: FakeOpenAI) -> None:
    github = FakeGitHub()
    with (
        rep_client(
            create_app(
                openai=fake_openai.client(),
                providers=Providers(github.provider()),
                learn_your_voice=False,
            )
        ) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        query = dict(
            parse_qsl(
                urlsplit(str(rpc.call("connection.start", {"provider": "github"})["url"])).query
            )
        )
        assert query["code_challenge_method"] == "S256"
        assert query["scope"] == "offline_access"
        client.get("/oauth/callback", params={"state": query["state"], "code": "github-code"})
        [connection] = rpc.call("connection.list")["connections"]
        assert connection["selected_repositories"] == 0
        assert connection.get("blocked_products", []) == []
        github_connector = next(
            c for c in rpc.call("connector.list")["connectors"] if c["id"] == "github"
        )
        assert github_connector["connections"][0]["selected_repositories"] == 0
        selected = rpc.call("github.repositories", {"connection_id": connection["id"]})
        assert [r["id"] for r in selected["repositories"]] == [1, 2]
        assert selected["selected_ids"] == []
        rpc.call("github.select", {"connection_id": connection["id"], "repository_ids": [1]})
        [after_select] = rpc.call("connection.list")["connections"]
        assert after_select["selected_repositories"] == 1
        github_connector_after = next(
            c for c in rpc.call("connector.list")["connectors"] if c["id"] == "github"
        )
        assert github_connector_after["connections"][0]["selected_repositories"] == 1
        assert rpc.call("github.repositories", {"connection_id": connection["id"]})[
            "selected_ids"
        ] == [1]
        with pytest.raises(RpcError):
            rpc.call("github.select", {"connection_id": connection["id"], "repository_ids": [99]})
        github.login = "renamed"
        query = dict(
            parse_qsl(
                urlsplit(str(rpc.call("connection.start", {"provider": "github"})["url"])).query
            )
        )
        client.get("/oauth/callback", params={"state": query["state"], "code": "github-code"})
        [again] = rpc.call("connection.list")["connections"]
        assert again["id"] == connection["id"]
        assert rpc.call("github.repositories", {"connection_id": again["id"]})["selected_ids"] == [
            1
        ]
        assert "server-only-github-token" not in str(selected)
        rpc.call("connection.remove", {"connection_id": connection["id"]})
        assert rpc.call("connection.list")["connections"] == []
        assert any(
            r.method == "DELETE" and "/applications/github-id/grant" in r.url.path
            for r in github.requests
        )


@pytest.mark.parametrize(
    ("limit", "waited"),
    [
        ({"retry_after": 7}, [7.0]),
        ({"status": 429, "retry_after": 7}, [7.0]),
        ({"reset_in": 30}, [30.0]),
        # A secondary limit that names no wait: GitHub says to wait at least a minute.
        ({}, [60.0]),
    ],
)
def test_a_github_rate_limit_is_waited_out(
    fake_openai: FakeOpenAI, limit: dict[str, int], waited: list[float]
) -> None:
    clock = MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))
    github, waits = FakeGitHub(lambda: clock.now), list[float]()

    async def wait(seconds: float) -> None:
        waits.append(seconds)
        await wait_out(clock, seconds)

    with _connected(fake_openai, github, clock, wait) as rpc:
        github.over_limit(1, **limit)
        called = run_tool(fake_openai, rpc, "ListGitHubRepositories", {})

    assert waits == waited
    assert [c["repositories"] for c in called.result["connections"]] == [
        [{"id": 1, "full_name": "acme/private"}]
    ]


def test_a_github_rate_limit_beyond_two_minutes_is_said_plainly_not_called_lost_access(
    fake_openai: FakeOpenAI,
) -> None:
    clock = MovableClock(datetime(2026, 10, 9, 15, 0, tzinfo=UTC))
    github, waits = FakeGitHub(lambda: clock.now), list[float]()

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    with _connected(fake_openai, github, clock, wait) as rpc:
        github.over_limit(1, reset_in=40 * 60)
        called = run_tool(fake_openai, rpc, "ListGitHubRepositories", {})
        [connection] = rpc.call("connection.list")["connections"]

    assert waits == []
    assert called.result == {
        "error": "GitHub allows this account no more requests for now. Try again in about 40"
        " minutes."
    }
    assert connection["state"] == "connected"


@contextmanager
def _connected(
    fake_openai: FakeOpenAI,
    github: FakeGitHub,
    clock: MovableClock,
    wait: Callable[[float], Awaitable[None]],
) -> Generator[Rpc]:
    app = create_app(
        openai=fake_openai.client(),
        providers=Providers(github.provider(), wait=wait),
        clock=clock,
        learn_your_voice=False,
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        url = str(rpc.call("connection.start", {"provider": "github"})["url"])
        state = dict(parse_qsl(urlsplit(url).query))["state"]
        client.get("/oauth/callback", params={"state": state, "code": "github-code"})
        [connection] = rpc.call("connection.list")["connections"]
        rpc.call("github.select", {"connection_id": connection["id"], "repository_ids": [1]})
        yield rpc
