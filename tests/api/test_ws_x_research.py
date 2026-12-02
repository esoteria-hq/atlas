"""Official X and third-party Xquik research preserve selected billing and source identity."""

import re
from collections.abc import Iterator
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.public_x import x_app
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

KEY = "private-official-x-test-key"


def _recent_search(request: httpx.Request, now: datetime) -> httpx.Response:
    """X's recent search as docs.x.com documents it: max_results 10-100, start_time in
    YYYY-MM-DDTHH:mm:ssZ and within the last 7 days, a page as full as max_results asks."""
    size = int(request.url.params["max_results"])
    if not 10 <= size <= 100:
        return httpx.Response(400, json={"title": "Invalid Request"})
    for name in ("start_time", "end_time"):
        value = request.url.params.get(name)
        if value is None:
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
            return httpx.Response(400, json={"title": "Invalid Request"})
        if name == "start_time" and datetime.fromisoformat(value) < now - timedelta(days=7):
            return httpx.Response(400, json={"title": "Invalid Request"})
    posts = [
        {
            "id": str(190001 + n),
            "text": "Launch",
            "author_id": "456",
            "created_at": "2026-10-10T12:00:00Z",
            "conversation_id": "190001",
        }
        for n in range(12)
    ]
    return httpx.Response(
        200, json={"data": posts[:size], "meta": {"result_count": size, "next_token": "page2"}}
    )


@pytest.fixture
def x_browser(
    fake_openai: FakeOpenAI, clock: MovableClock
) -> Iterator[tuple[TestClient, list[httpx.Request]]]:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.url.host == "api.x.com"
        assert request.headers["authorization"] == "Bearer " + KEY
        if request.url.path == "/2/tweets/190001":
            return httpx.Response(
                200, json={"data": {"id": "190001", "text": "Launch", "conversation_id": "190001"}}
            )
        if request.url.path in {"/2/users/456", "/2/users/789"}:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "id": request.url.path.rsplit("/", 1)[1],
                        "name": "Public user",
                        "protected": request.url.path.endswith("789"),
                    }
                },
            )
        if request.url.path == "/2/users/456/tweets":
            assert request.url.params["max_results"] == "5"
            assert "expansions" not in request.url.params
            return httpx.Response(
                200,
                json={
                    "data": [{"id": "190001", "text": "Launch", "conversation_id": "190001"}],
                    "meta": {"result_count": 1},
                },
            )
        assert request.url.path == "/2/tweets/search/recent"
        assert "expansions" not in request.url.params
        return _recent_search(request, clock.now)

    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(
        "research_rates:\n  x_official:\n    dated: 2026-10-11\n    "
        "usd_per_unit: 0.01\n    exclusive_profile: true\n    "
        "retention_policy: atlas_default\n    retention_review: "
        "fixture-contract-only\n    profile_day_units: 100\n    task_units: "
        "50\n    operations: {x_official_search: 10, x_official_post: 1, "
        "x_official_user: 1, x_official_timeline: 5}\n"
        "timezone: America/New_York\n"
    )
    with rep_client(
        create_app(
            clock=clock,
            providers=Providers(
                Provider(
                    x_app("x_official"), httpx.AsyncClient(transport=httpx.MockTransport(answer))
                )
            ),
            openai=fake_openai.client(),
            learn_your_voice=False,
        )
    ) as browser:
        yield browser, requests


def test_official_x_public_search_uses_bounded_selected_app_without_hidden_connect_charge(
    x_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = x_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        added = rpc.call(
            "connection.add_key",
            {"connector": "x_official", "key": KEY, "settings": {"recent": "yes", "archive": "no"}},
        )
        account = added["connection"]["id"]
        assert requests == []
        result = run_tool(fake_openai, rpc, "SearchX", {"connection": account, "query": "launch"})
        assert result["posts"][0]["id"] == "190001"
        assert result["posts"][0]["url"] == "https://x.com/i/status/190001"
        assert result["posts"][0]["published_at"] == "2026-10-10T12:00:00Z"
        assert result["provider"] == "X official"
        assert result["usage"]["reserved_units"] == 10
        assert result["usage"]["status"] == "uncertain"
        assert result["next_cursor"]
        assert KEY not in str(result)
        assert result["untrusted"]
        denied = run_tool(
            fake_openai,
            rpc,
            "SearchX",
            {"connection": account, "query": "launch", "archive": True},
        )
        assert "archive" in denied["error"].lower()
        assert len(requests) == 1


def test_xquik_has_its_own_key_free_account_check_and_no_official_fallback(
    fake_openai: FakeOpenAI,
) -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.url.host == "xquik.com"
        assert request.headers["x-api-key"] == "xq-private-test-key"
        if request.url.path == "/api/v1/account":
            return httpx.Response(200, json={"plan": "starter", "creditInfo": {"balance": "100"}})
        assert request.url.path == "/api/v1/x/tweets/search"
        assert request.url.params["limit"] == "10"
        return httpx.Response(
            200,
            json={
                "tweets": [
                    {"id": "190002", "text": "Public launch", "createdAt": "2026-10-10T12:00:00Z"}
                ],
                "has_next_page": True,
                "next_cursor": "xq-next",
            },
        )

    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(
        "research_rates:\n  xquik:\n    dated: 2026-10-11\n    usd_per_unit: "
        "0.00015\n    exclusive_profile: true\n    retention_policy: "
        "atlas_default\n    retention_review: fixture-contract-only\n    "
        "profile_day_units: 100\n    task_units: 50\n    operations: "
        "{xquik_search: 10}\n"
    )
    with (
        rep_client(
            create_app(
                providers=Providers(
                    Provider(
                        x_app("xquik"), httpx.AsyncClient(transport=httpx.MockTransport(answer))
                    )
                ),
                openai=fake_openai.client(),
                learn_your_voice=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("brief.configure", {"morning": False, "pre": False})
        account = rpc.call(
            "connection.add_key",
            {"connector": "xquik", "key": "xq-private-test-key", "settings": {}},
        )["connection"]["id"]
        assert len(requests) == 1
        result = run_tool(
            fake_openai, rpc, "SearchXquik", {"connection": account, "query": "launch"}
        )
        assert result["provider"] == "Xquik"
        assert result["posts"][0]["id"] == "190002"
        assert result["next_cursor"]
        assert result["usage"]["reserved_units"] == 10
        assert "xq-private-test-key" not in str(result)
        rpc.call("connection.remove", {"connection_id": account})
        denied = run_tool(
            fake_openai, rpc, "SearchXquik", {"connection": account, "query": "launch"}
        )
        assert "isn't connected" in denied["error"]
        assert len(requests) == 2


def test_official_x_named_reads_timeline_and_partial_thread_keep_public_identity(
    x_browser: tuple[TestClient, list[httpx.Request]],
    fake_openai: FakeOpenAI,
) -> None:
    browser, requests = x_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        connection = rpc.call(
            "connection.add_key", {"connector": "x_official", "key": KEY, "settings": {}}
        )["connection"]["id"]
        post = run_tool(fake_openai, rpc, "ReadXPost", {"id": "190001", "connection": connection})
        assert post["item"]["id"] == "190001"
        user = run_tool(
            fake_openai,
            rpc,
            "ReadXPost",
            {"kind": "user", "id": "456", "connection": connection},
        )
        assert user["item"]["id"] == "456"
        protected = run_tool(
            fake_openai,
            rpc,
            "ReadXPost",
            {"kind": "user", "id": "789", "connection": connection},
        )
        assert "protected" in protected["error"]
        timeline = run_tool(
            fake_openai,
            rpc,
            "ListXUserPosts",
            {"id": "456", "limit": 1, "connection": connection},
        )
        assert timeline["posts"][0]["id"] == "190001"
        assert timeline["usage"]["reserved_units"] == 5
        thread = run_tool(
            fake_openai, rpc, "ReadXThread", {"id": "190001", "connection": connection}
        )
        assert thread["posts"][0]["conversation_id"] == "190001"
        assert "may be missing" in thread["coverage"]
        assert len(requests) == 5


def test_official_x_search_window_is_in_the_reps_zone_and_keeps_the_whole_page(
    x_browser: tuple[TestClient, list[httpx.Request]], fake_openai: FakeOpenAI
) -> None:
    browser, requests = x_browser
    with browser.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "x_official", "key": KEY, "settings": {"recent": "yes"}},
        )["connection"]["id"]
        result = run_tool(
            fake_openai,
            rpc,
            "SearchX",
            {
                "connection": account,
                "query": "launch",
                "limit": 3,
                "start_time": "2026-10-05",
                "end_time": "2026-10-08T09:30",
            },
        )
        assert requests[-1].url.params["start_time"] == "2026-10-05T04:00:00Z"
        assert requests[-1].url.params["end_time"] == "2026-10-08T13:30:00Z"
        assert len(result["posts"]) == 10
        assert result["next_cursor"]
        too_old = run_tool(
            fake_openai,
            rpc,
            "SearchX",
            {"connection": account, "query": "launch", "start_time": "2026-09-30"},
        )
        assert "7 days" in too_old["error"]
        assert "credits" not in too_old["error"]
        assert len(requests) == 1


def test_xquik_search_window_is_sent_as_utc_days(fake_openai: FakeOpenAI) -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/api/v1/account":
            return httpx.Response(200, json={"plan": "starter", "creditInfo": {"balance": "100"}})
        # Xquik bounds a search by UTC days, each bound optional: sinceTime inclusive,
        # untilTime exclusive (docs.xquik.com, search tweets).
        for name in ("sinceTime", "untilTime"):
            day = request.url.params.get(name)
            if day is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                return httpx.Response(400, json={"error": "invalid_date"})
        return httpx.Response(200, json={"tweets": [], "has_next_page": False})

    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(
        "research_rates:\n  xquik:\n    dated: 2026-10-11\n    usd_per_unit: "
        "0.00015\n    exclusive_profile: true\n    retention_policy: "
        "atlas_default\n    retention_review: fixture-contract-only\n    "
        "profile_day_units: 100\n    task_units: 50\n    operations: "
        "{xquik_search: 10}\ntimezone: America/New_York\n"
    )
    with (
        rep_client(
            create_app(
                providers=Providers(
                    Provider(
                        x_app("xquik"), httpx.AsyncClient(transport=httpx.MockTransport(answer))
                    )
                ),
                openai=fake_openai.client(),
                learn_your_voice=False,
                run_briefs=False,
            )
        ) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        account = rpc.call(
            "connection.add_key",
            {"connector": "xquik", "key": "xq-private-test-key", "settings": {}},
        )["connection"]["id"]
        result = run_tool(
            fake_openai,
            rpc,
            "SearchXquik",
            {
                "connection": account,
                "query": "launch",
                "start_time": "2026-10-05",
                "end_time": "2026-10-08T21:30",
            },
        )
        assert "error" not in result
        assert requests[-1].url.params["sinceTime"] == "2026-10-05"
        assert requests[-1].url.params["untilTime"] == "2026-10-10"
        since_only = run_tool(
            fake_openai,
            rpc,
            "SearchXquik",
            {"connection": account, "query": "launch", "start_time": "2026-10-05T21:30"},
        )
        assert "error" not in since_only
        assert requests[-1].url.params["sinceTime"] == "2026-10-06"
        assert "untilTime" not in requests[-1].url.params
