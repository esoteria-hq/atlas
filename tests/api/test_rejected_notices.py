"""Every notice a receiver refuses is a Rejected notice: kept with its provider, route and reason,
never its content, logged, and read back by `atlas trace why --source`."""

import json
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import notices
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_slack_events import ROUTE, configured, deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack
from tests.trace_command_cases import atlas


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def kept() -> list[notices.Rejected]:
    with closing(connect()) as database:
        return notices.rejected(database)


def test_slack_refusals_are_kept_with_why_and_never_what_the_message_said(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    caplog: pytest.LogCaptureFixture,
    isolated_home: Path,
) -> None:
    configured(rpc, browser, fake_slack, fake_openai)
    assert deliver(browser, clock, payload(), secret="wrong-secret").status_code == 401
    reaction = json.loads(payload("Ev2"))
    reaction["event"] = {"type": "reaction_added", "reaction": "tada", "item": {"ts": "1.2"}}
    assert deliver(browser, clock, json.dumps(reaction).encode()).status_code == 400
    elsewhere = json.loads(payload("Ev3"))
    elsewhere["event"]["channel"] = "COTHER"
    assert deliver(browser, clock, json.dumps(elsewhere).encode()).status_code == 403

    kept_now = kept()
    assert [
        (each.provider, each.route, each.reason, each.status) for each in reversed(kept_now)
    ] == [
        ("slack", ROUTE, "bad or stale signature", 401),
        ("slack", ROUTE, "a kind of event Atlas doesn't follow", 400),
        (
            "slack",
            ROUTE,
            "another workspace, a removed connection or a conversation not the user's",
            403,
        ),
    ]
    assert kept_now[1].detail == "reaction_added"
    assert "callback preview is obsolete" not in str(kept_now)
    assert "slack notice refused on route" in caplog.text
    assert "callback preview is obsolete" not in caplog.text
    answer = atlas(isolated_home, "trace", "why", "--source", "slack")
    assert (
        "1 slack notice(s) refused at the door:"
        " a kind of event Atlas doesn't follow (reaction_added)" in answer
    )


def test_refusals_past_7_days_go() -> None:
    with closing(connect()) as database:
        notices.refused(database, "slack", "r1", "too large", status=413, now=0.0)
        notices.refused(database, "slack", "r1", "too large", status=413, now=8 * 86400.0)

        assert [each.received_at for each in notices.rejected(database)] == [8 * 86400.0]


def test_a_flood_of_refused_notices_keeps_at_most_a_hundred_an_hour(
    browser: TestClient, clock: MovableClock
) -> None:
    for _ in range(120):
        answer = browser.post(f"/events/slack/{'0' * 32}", content=b"{}")
        assert answer.status_code == 404, answer.text

    assert len(kept()) == 100
    clock.now = clock.now + timedelta(hours=1)
    browser.post(f"/events/slack/{'0' * 32}", content=b"{}")
    assert len(kept()) == 101
