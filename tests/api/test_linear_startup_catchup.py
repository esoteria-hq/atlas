"""Organization-wide Linear notices and startup catch-up reach the user's own issues."""

from collections.abc import Callable
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_instant_linear import delivered, issue_event
from tests.api.test_instant_linear import linear_options as linear_options
from tests.api.test_instant_linear import route_broker as route_broker
from tests.api.test_instant_sources import eventually
from tests.api.test_ws_linear import Linear, connect
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_route_broker import FakeRouteBroker
from tests.waits import HANG_GUARD


@pytest.mark.parametrize("still_involved", [True, False])
def test_the_reps_issue_in_an_organization_binding_reaches_investigation(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
    linear: Linear,
    still_involved: bool,
) -> None:
    import time

    linear.member = "user-rep"
    if not still_involved:
        linear.objects["22222222-2222-4222-8222-222222222222"] = {
            "assignee": {"id": "someone-else"}
        }
    fake_openai.reply("Connected source assessed privately.")
    connect(rpc, browser)
    wait_calls(rpc, fake_openai, 1)
    [asked] = eventually(lambda: route_broker.ops("linear"), bool)
    fake_openai.reply("Prepared the pilot's next step quietly.")

    assert delivered(browser, asked["route"], issue_event(assigneeId="user-rep"), "mine")[
        "accepted"
    ]

    if not still_involved:
        time.sleep(1.5)
        assert len(fake_openai.requests) == 1
        return
    wait_calls(rpc, fake_openai, 2)
    assert any("Ship Friday" in str(request["input"]) for request in fake_openai.requests), [
        str(request["input"])[:1400] for request in fake_openai.requests
    ]


def test_linear_restart_recovers_all_pages_once_then_never_polls(
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    import time
    from contextlib import closing
    from datetime import UTC, datetime, timedelta

    from atlas import paths
    from atlas.integrations import linear_events as bindings
    from atlas.store import db
    from tests.api.rep_client import rep_client
    from tests.api.test_ws_linear import Linear

    clock = MovableClock(datetime(2026, 10, 9, 15, tzinfo=UTC))
    service = Linear()
    service.member = "user-rep"
    pages: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        return startup_reply(service, pages, lambda: changed, request)

    broker = FakeRouteBroker()
    monkeypatch.setenv("LINEAR_WEBHOOK_SECRET", "linear-app-webhook-secret-0123")

    fake_openai.reply("Connected source assessed privately.")
    with (
        rep_client(restart_engine(fake_openai, clock, broker, answer)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connect(rpc, browser)
        wait_calls(rpc, fake_openai, 1)
        deadline = time.monotonic() + HANG_GUARD
        while True:
            with closing(db.connect()) as database:
                initialized = database.execute(
                    "SELECT 1 FROM source_positions WHERE product LIKE 'startup:linear:%'"
                ).fetchone()
            if initialized:
                break
            assert time.monotonic() < deadline
            time.sleep(0.02)
        clock.now += timedelta(hours=1)
        changed = (clock() - timedelta(minutes=30)).isoformat()
        paths.config_file().write_text("proactivity:\n  enabled: false\n")
        raw = json.loads(issue_event(assigneeId="user-rep"))
        raw["webhookTimestamp"] = int(clock().timestamp() * 1000)
        route = broker.ops("linear")[0]["route"]
        assert delivered(browser, route, json.dumps(raw).encode(), "delayed-old")["accepted"]
        bound = bindings.load(route)
        assert bound is not None
        from dataclasses import replace

        bindings.save(route, replace(bound, revision=bound.revision + 1))

    paths.config_file().write_text("proactivity:\n  enabled: true\n")
    service.description = "The buyer approved the pilot while Atlas was offline."
    fake_openai.reply("Prepared the approved pilot's next step quietly.")
    with (
        rep_client(restart_engine(fake_openai, clock, broker, answer)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        wait_calls(rpc, fake_openai, 2)
        assert "approved the pilot while Atlas was offline" in str(
            fake_openai.requests[-1]["input"]
        )
        assert len(pages) == 2
        assert pages[0]["variables"]["filter"]["or"][0]["assignee"]["id"]["eq"] == "user-rep"
        assert pages[0]["variables"]["filter"] == pages[1]["variables"]["filter"]
        clock.now += timedelta(days=1)
        time.sleep(1.2)
        assert len(pages) == 2

    with (
        rep_client(restart_engine(fake_openai, clock, broker, answer)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        time.sleep(2)
        assert len(fake_openai.requests) == 2


def restart_engine(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    broker: FakeRouteBroker,
    answer: Callable[[httpx.Request], httpx.Response],
) -> FastAPI:
    from atlas.api.app import create_app
    from atlas.integrations.oauth import OAuthApp
    from atlas.integrations.providers import Provider, Providers

    oauth = OAuthApp(
        "linear",
        "Linear",
        "client",
        "secret",
        "https://linear.app/oauth/authorize",
        "https://api.linear.app/oauth/token",
        ("read", "write"),
    )
    return create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(
            Provider(oauth, httpx.AsyncClient(transport=httpx.MockTransport(answer)))
        ),
        route_broker=cast(Any, broker),
        observe_sources=True,
        learn_your_voice=False,
    )


def startup_reply(
    service: Linear,
    pages: list[dict[str, Any]],
    updated_at: Callable[[], str],
    request: httpx.Request,
) -> httpx.Response:
    import json

    if request.url.path == "/graphql":
        body = json.loads(request.content)
        if "AtlasStartupIssues" in body["query"]:
            pages.append(body)
            after = body["variables"]["after"]
            return httpx.Response(
                200,
                json={
                    "data": {
                        "issues": {
                            "nodes": []
                            if after is None
                            else [
                                {
                                    "id": "22222222-2222-4222-8222-222222222222",
                                    "updatedAt": updated_at(),
                                    "team": {"id": "11111111-1111-4111-8111-111111111111"},
                                    "assignee": {"id": "user-rep"},
                                }
                            ],
                            "pageInfo": {
                                "hasNextPage": after is None,
                                "endCursor": "second" if after is None else None,
                            },
                        }
                    }
                },
            )
    response = service.answer(request)
    if (
        request.url.path == "/graphql"
        and "query AtlasIssue(" in json.loads(request.content)["query"]
    ):
        payload = response.json()
        if response.status_code == 200 and payload.get("data", {}).get("issue"):
            payload["data"]["issue"]["updatedAt"] = updated_at()
            return httpx.Response(response.status_code, json=payload)
    return response


@pytest.mark.parametrize("work", ["completed", "failed", "revised"])
def test_a_signed_online_issue_update_is_not_reinvestigated_after_restart(
    fake_openai: FakeOpenAI, clock: MovableClock, monkeypatch: pytest.MonkeyPatch, work: str
) -> None:
    import json
    import time
    from datetime import timedelta

    from tests.api.rep_client import rep_client

    service = Linear()
    service.member = "user-rep"
    broker = FakeRouteBroker()
    pages: list[dict[str, Any]] = []
    changed = clock().isoformat()
    monkeypatch.setenv("LINEAR_WEBHOOK_SECRET", "linear-app-webhook-secret-0123")

    def answer(request: httpx.Request) -> httpx.Response:
        return startup_reply(service, pages, lambda: changed, request)

    fake_openai.reply("Connected source assessed privately.")
    with (
        rep_client(restart_engine(fake_openai, clock, broker, answer)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        connect(rpc, browser)
        wait_calls(rpc, fake_openai, 1)
        time.sleep(0.7)
        clock.now += timedelta(hours=1)
        changed = clock().isoformat()
        service.description = "The signed online pilot change was already investigated."
        if work == "failed":
            fake_openai.fail(400, "investigation_failed")
        else:
            fake_openai.reply("Assessed the online pilot change quietly.")
        raw = json.loads(issue_event(assigneeId="user-rep"))
        raw["webhookTimestamp"] = int(clock().timestamp() * 1000)
        route = broker.ops("linear")[0]["route"]
        assert delivered(browser, route, json.dumps(raw).encode(), "online-version")["accepted"]
        wait_calls(rpc, fake_openai, 2)

    clock.now += timedelta(days=2)
    from contextlib import closing

    from atlas.store import db, observations

    with closing(db.connect()) as database:
        observations.forget_context(database, clock().timestamp())
        row = database.execute(
            "SELECT context_kept FROM proactive_observations WHERE source='linear.issue'"
        ).fetchone()
        assert row == (0,)
    if work == "revised":
        from dataclasses import replace

        from atlas.integrations import linear_events as bindings

        bound = bindings.load(route)
        assert bound is not None
        bindings.save(route, replace(bound, revision=bound.revision + 1))
    if work != "completed":
        fake_openai.reply("Investigated the issue under current eligible work.")
    with (
        rep_client(restart_engine(fake_openai, clock, broker, answer)) as browser,
        browser.websocket_connect("/ws") as socket,
    ):
        eventually(lambda: len(pages), lambda count: count == 2)
        if work == "completed":
            time.sleep(1.5)
            assert len(fake_openai.requests) == 2
        else:
            wait_calls(Rpc(socket), fake_openai, 3)


def test_scripted_linear_has_no_missed_issues_at_startup() -> None:
    from atlas.api.linear_startup import QUERY

    response = Linear().answer(
        httpx.Request(
            "POST",
            "https://api.linear.app/graphql",
            json={"query": QUERY, "variables": {"after": None, "filter": {}}},
        )
    )
    issues = response.json()["data"]["issues"]
    assert issues["nodes"] == []
    assert issues["pageInfo"]["hasNextPage"] is False
