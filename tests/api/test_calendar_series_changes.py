"""A calendar change wakes Atlas once for what a person would see changed: Google rewriting an
event's etag and updated time wakes nothing, and a change to a repeating meeting wakes Atlas
once, not once per occurrence (live 2026-10-25: Google touching one daily series made 730
Wake-ups, twice)."""

import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_google_events import calendar_read, calendar_tells_atlas, configured, useful
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def weekly_catch_up(clock: MovableClock, times: int = 30) -> Event:
    start = clock() + timedelta(days=1)
    return Event(
        "catchup",
        "Team Catch-Up",
        start,
        start + timedelta(minutes=30),
        attendees=[("sasha@acme.com", "accepted"), ("rep@acme.com", "accepted")],  # allow-word: rep
        organizer="sasha@acme.com",
        every_week=times,
    )


def read_again(rpc: Rpc, google: FakeGoogle, account: str, clock: MovableClock) -> None:
    """The calendar's channel tells Atlas, and Atlas has read the calendar again."""
    reads = len([c for c in google.calls("www.googleapis.com") if c.url.path.endswith("/events")])
    calendar_tells_atlas(account, clock)
    deadline = time.monotonic() + HANG_GUARD
    while (
        len([c for c in google.calls("www.googleapis.com") if c.url.path.endswith("/events")])
        <= reads
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(0.8)


def connected(
    rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI, clock: MovableClock
) -> str:
    """The calendar connected and its first read (which wakes nothing) finished."""
    account = configured(rpc, browser, google, model, "calendar", ["primary"])
    calendar_read(google)
    read_again(rpc, google, account, clock)
    return account


def wake_ups(rpc: Rpc) -> int:
    return len(rpc.call("execution.list")["cards"])


def test_a_new_repeating_meeting_wakes_atlas_once_not_once_per_occurrence(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connected(rpc, browser, fake_google, fake_openai, clock)
    fake_google.calendar("rep@acme.com").add(weekly_catch_up(clock))
    useful(fake_openai, "New daily catch-up")

    read_again(rpc, fake_google, account, clock)
    wait_calls(rpc, fake_openai, 2)

    assert wake_ups(rpc) == 1
    assert "Team Catch-Up" in str(fake_openai.requests[1]["input"])
    assert "repeating" in str(fake_openai.requests[1]["input"])


def test_google_touching_a_repeating_meeting_with_nothing_changed_wakes_nothing(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calendar = fake_google.calendar("rep@acme.com")
    calendar.add(weekly_catch_up(clock))
    account = connected(rpc, browser, fake_google, fake_openai, clock)

    calendar.touch("catchup")
    read_again(rpc, fake_google, account, clock)
    calendar.touch("catchup")
    read_again(rpc, fake_google, account, clock)

    assert len(fake_openai.requests) == 1
    assert wake_ups(rpc) == 0


def test_google_touching_a_single_meeting_with_nothing_changed_wakes_nothing(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calendar = fake_google.calendar("rep@acme.com")
    calendar.add(weekly_catch_up(clock, times=1))
    account = connected(rpc, browser, fake_google, fake_openai, clock)

    calendar.touch("catchup")
    read_again(rpc, fake_google, account, clock)

    assert len(fake_openai.requests) == 1
    assert wake_ups(rpc) == 0


def test_a_real_change_to_the_whole_series_wakes_atlas_once(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calendar = fake_google.calendar("rep@acme.com")
    calendar.add(weekly_catch_up(clock))
    account = connected(rpc, browser, fake_google, fake_openai, clock)
    series = calendar.find("catchup")
    assert series is not None
    series.description = "Bring the pilot numbers."
    useful(fake_openai, "Catch-up agenda changed")

    calendar.touch("catchup")
    read_again(rpc, fake_google, account, clock)
    wait_calls(rpc, fake_openai, 2)

    assert wake_ups(rpc) == 1
    assert "Bring the pilot numbers." in str(fake_openai.requests[1]["input"])


def test_moving_one_occurrence_wakes_atlas_for_that_occurrence(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calendar = fake_google.calendar("rep@acme.com")
    calendar.add(weekly_catch_up(clock))
    account = connected(rpc, browser, fake_google, fake_openai, clock)
    second = calendar.occurrences()[1]
    useful(fake_openai, "One catch-up moved")

    calendar.move(
        second.occurrence_id, second.start + timedelta(hours=2), second.end + timedelta(hours=2)
    )
    read_again(rpc, fake_google, account, clock)
    wait_calls(rpc, fake_openai, 2)

    assert wake_ups(rpc) == 1
    assert second.occurrence_id in str(fake_openai.requests[1]["input"])


def test_cancelling_one_occurrence_and_then_another_wakes_atlas_for_each(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calendar = fake_google.calendar("rep@acme.com")
    calendar.add(weekly_catch_up(clock))
    account = connected(rpc, browser, fake_google, fake_openai, clock)
    first, second = calendar.occurrences()[1:3]
    useful(fake_openai, "One catch-up cancelled")
    useful(fake_openai, "Another catch-up cancelled")

    calendar.cancel(first.occurrence_id)
    read_again(rpc, fake_google, account, clock)
    wait_calls(rpc, fake_openai, 2)
    calendar.cancel(second.occurrence_id)
    read_again(rpc, fake_google, account, clock)
    wait_calls(rpc, fake_openai, 3)

    assert wake_ups(rpc) == 2


def test_deleting_a_whole_repeating_meeting_wakes_atlas_once(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calendar = fake_google.calendar("rep@acme.com")
    calendar.add(weekly_catch_up(clock))
    account = connected(rpc, browser, fake_google, fake_openai, clock)
    useful(fake_openai, "Catch-up cancelled for good")

    calendar.cancel("catchup")
    read_again(rpc, fake_google, account, clock)
    wait_calls(rpc, fake_openai, 2)

    assert wake_ups(rpc) == 1
