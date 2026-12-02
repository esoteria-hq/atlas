"""A Wake-up for a moved meeting reads each of its times with its weekday on the user's clock, so
the model never works one out itself (ESO-282: a question named "Friday 21st" for Saturday 21
November)."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.proactive.event_messages import FRESH_READ
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_google_events import (
    calendar_read,
    calendar_tells_atlas,
    configured,
    useful,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event

# The address `configured` connects.
USER = "rep@acme.com"  # allow-word: rep


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_a_moved_meetings_old_and_new_times_reach_the_wake_up_with_their_weekdays(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    # Saturday 10 October, 17:00 in London; moved a day later, to Sunday.
    config.save_rep_timezone("Europe/London")
    fake_google.calendar(USER).add(
        Event(
            "demo",
            "Northwind demo",
            datetime(2026, 10, 10, 16, 0, tzinfo=UTC),
            datetime(2026, 10, 10, 16, 45, tzinfo=UTC),
            attendees=[(USER, "accepted"), ("dana@northwind.io", "accepted")],
            organizer="dana@northwind.io",
        )
    )
    account = configured(rpc, browser, fake_google, fake_openai, "calendar", ["primary"])
    calendar_read(fake_google)
    fake_google.calendar(USER).move(
        "demo",
        datetime(2026, 10, 11, 16, 0, tzinfo=UTC),
        datetime(2026, 10, 11, 16, 45, tzinfo=UTC),
    )
    useful(fake_openai, "Dana moved the demo")
    calendar_tells_atlas(account, clock)
    wait_calls(rpc, fake_openai, 2)

    request = str(fake_openai.requests[1]["input"])
    first_look, fresh = request[: request.index(FRESH_READ)], request[request.index(FRESH_READ) :]
    for read in (first_look, fresh):
        assert "Sunday, October 11, 2026, 17:00" in read, read
    assert "Saturday, October 10, 2026, 17:00" in first_look, first_look
