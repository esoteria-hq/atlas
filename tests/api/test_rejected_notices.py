"""Every notice a receiver refuses is a Rejected notice: kept with its provider, route and reason,
never its content, logged, and read back by `atlas trace why --source`."""

import json
import logging
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.notice_refusals import note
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
    assert f"slack notice refused on route {ROUTE[:4]}…" in caplog.text
    assert ROUTE not in caplog.text, "a route is the address anyone can post to"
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


def test_junk_to_one_route_hides_no_refusal_on_another() -> None:
    with closing(connect()) as database:
        for at in range(150):
            notices.refused(database, "slack", "f" * 32, "unknown binding", status=404, now=at)
            notices.refused(database, "slack", "a" * 32, "bad signature", status=401, now=at)

        assert notices.refused(database, "slack", "b" * 32, "bad signature", status=401, now=200)
        assert notices.refused(database, "github", "e" * 32, "unknown route", status=404, now=200)
        assert not notices.refused(
            database, "slack", "c" * 32, "unknown binding", status=404, now=200
        )
        assert not notices.refused(
            database, "slack", "a" * 32, "bad signature", status=401, now=200
        )


def test_refused_notices_past_the_cap_are_counted_in_one_line_when_the_hour_is_out(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with closing(connect()) as database, caplog.at_level(logging.WARNING):
        for at in range(notices.MOST_KEPT_AN_HOUR_ON_A_ROUTE + 30):
            note(database, "slack", "f" * 32, "unknown binding", status=404, now=at)
        note(database, "slack", "f" * 32, "unknown binding", status=404, now=4000)

    said = [r.getMessage() for r in caplog.records if r.name == "atlas.api.notice_refusals"]
    assert len(said) == notices.MOST_KEPT_AN_HOUR_ON_A_ROUTE + 2, said[-3:]
    assert said[-2] == (
        "30 more refused slack notices on unknown routes were dropped, past the 100 an hour kept"
    ), said[-2]


def test_routes_sharing_their_first_four_characters_count_their_dropped_refusals_apart(
    caplog: pytest.LogCaptureFixture,
) -> None:
    flooded, other = "abcd" + "1" * 28, "abcd" + "2" * 28
    with closing(connect()) as database, caplog.at_level(logging.WARNING):
        for at in range(notices.MOST_KEPT_AN_HOUR_ON_A_ROUTE + 30):
            note(database, "slack", flooded, "bad signature", status=401, now=at)
        note(database, "slack", other, "bad signature", status=401, now=200)
        note(database, "slack", flooded, "bad signature", status=401, now=4000)

    said = [r.getMessage() for r in caplog.records if r.name == "atlas.api.notice_refusals"]
    dropped = "30 more refused slack notices on route abcd… were dropped, past the 100 an hour kept"
    assert said[-3] == "slack notice refused on route abcd…: bad signature ", said[-4:]
    assert said[-2] == dropped, "the count goes before the flooded route's next line"
    assert said.count(dropped) == 1


def test_signed_notices_atlas_does_not_use_never_crowd_out_a_refusal_on_their_route(
    caplog: pytest.LogCaptureFixture,
) -> None:
    route, unused = "a" * 32, "a kind of change Atlas doesn't follow"
    with closing(connect()) as database, caplog.at_level(logging.WARNING):
        for at in range(notices.MOST_KEPT_AN_HOUR_ON_A_ROUTE + 30):
            note(database, "github", route, unused, status=200, now=at)
        note(database, "github", route, "bad signature", status=401, now=200)

    assert [each.reason for each in kept() if each.status == 401] == ["bad signature"]
    assert len([each for each in kept() if each.status == 200]) == 100
    said = [r.getMessage() for r in caplog.records if r.name == "atlas.api.notice_refusals"]
    assert said[-1] == "github notice refused on route aaaa…: bad signature ", said[-3:]
