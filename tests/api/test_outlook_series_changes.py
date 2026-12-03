"""An Outlook calendar change wakes Atlas once for what a person would see changed, as a Google one
does (`test_calendar_series_changes`): Graph rewriting an event's changeKey wakes nothing, and a
change to a series wakes Atlas once, not once per occurrence."""

import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_graph_events import configured, graph_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def occurrence(day: int, change_key: str, *, subject: str = "Team Catch-Up") -> dict[str, Any]:
    return {
        "id": f"catchup-{day}",
        "subject": subject,
        "start": {"dateTime": f"2026-10-{day:02d}T15:00:00.0000000", "timeZone": "UTC"},
        "end": {"dateTime": f"2026-10-{day:02d}T15:30:00.0000000", "timeZone": "UTC"},
        "isCancelled": False,
        "type": "occurrence",
        "seriesMasterId": "catchup",
        "originalStart": f"2026-10-{day:02d}T15:00:00Z",
        "attendees": [
            {"emailAddress": {"address": "sasha@contoso.com"}, "status": {"response": "accepted"}}
        ],
        "changeKey": change_key,
        "lastModifiedDateTime": f"2026-10-10T0{len(change_key) % 10}:00:00Z",
    }


DAYS = range(12, 19)


def series_on_the_calendar(microsoft: FakeMicrosoft, change_key: str, **seen: Any) -> None:
    for day in DAYS:
        microsoft.answer("GET", f"/me/events/catchup-{day}", occurrence(day, change_key, **seen))
    microsoft.answer(
        "GET",
        "/me/calendarView/delta",
        {
            "value": [{"id": f"catchup-{day}"} for day in DAYS],
            "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/calendarView/delta"
            "?$deltatoken=next",
        },
    )


def read_again(rpc: Rpc, microsoft: FakeMicrosoft, account: str, clock: MovableClock) -> None:
    reads = len(microsoft.calls("/me/calendarView/delta"))
    graph_tells_atlas(account, clock)
    deadline = time.monotonic() + HANG_GUARD
    while len(microsoft.calls("/me/calendarView/delta")) <= reads:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(1.0)


def observed() -> list[str]:
    from atlas.store import db

    with closing(db.connect()) as database:
        return [
            row[0]
            for row in database.execute(
                "SELECT resource FROM proactive_observations WHERE source='graph.calendar'"
            )
        ]


def started_quiet(
    rpc: Rpc, browser: TestClient, microsoft: FakeMicrosoft, model: FakeOpenAI
) -> str:
    """Connected, with the calendar window's first read (which announces nothing) behind it."""
    microsoft.answer(
        "GET",
        "/me/calendarView/delta",
        {
            "value": [],
            "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/calendarView/delta"
            "?$deltatoken=next",
        },
    )
    account = configured(rpc, browser, microsoft, model)
    deadline = time.monotonic() + HANG_GUARD
    while not microsoft.calls("/me/calendarView/delta"):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    return account


def test_a_new_outlook_series_wakes_atlas_once_and_a_changekey_rewrite_wakes_nothing(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = started_quiet(rpc, browser, fake_microsoft, fake_openai)
    fake_openai.reply("A new weekly catch-up; nothing to do yet.")

    series_on_the_calendar(fake_microsoft, "AAA")
    read_again(rpc, fake_microsoft, account, clock)
    wait_calls(rpc, fake_openai, 2)
    series_on_the_calendar(fake_microsoft, "AAAB")
    read_again(rpc, fake_microsoft, account, clock)

    assert observed() == ["me/events/catchup"]
    assert len(fake_openai.requests) == 2


def test_a_real_change_to_an_outlook_series_wakes_atlas_once_more(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = started_quiet(rpc, browser, fake_microsoft, fake_openai)
    fake_openai.reply("A new weekly catch-up; nothing to do yet.")

    series_on_the_calendar(fake_microsoft, "AAA")
    read_again(rpc, fake_microsoft, account, clock)
    wait_calls(rpc, fake_openai, 2)
    series_on_the_calendar(fake_microsoft, "AAAB", subject="Pilot Catch-Up")
    read_again(rpc, fake_microsoft, account, clock)

    assert observed() == ["me/events/catchup", "me/events/catchup"]
