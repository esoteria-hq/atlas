"""routine.suggestions lists the connected calendar seven days ahead before it checks, at most
once an hour: meetings past the two days the pre-meeting briefs read earn Week ahead."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_calendar import Event

MAYA = "maya@northwind.io"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, MAYA)


def meeting(clock: MovableClock, event_id: str, title: str, days: float, guest: str) -> Event:
    start = clock.now + timedelta(days=days)
    return Event(event_id, title, start, start + timedelta(minutes=30), [(guest, "accepted")])


def week_listings(fake_google: FakeGoogle) -> int:
    """The engine's listings of Maya's calendar that reach seven days ahead."""
    return sum(
        1
        for read in fake_google.calendar_reads(MAYA)
        if (spans := (read.url.params.get("timeMin"), read.url.params.get("timeMax")))
        and all(spans)
        and _days_between(*spans) >= 7
    )


def _days_between(start: str | None, end: str | None) -> float:
    assert start and end
    return (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds() / 86_400


def offered(rpc: Rpc) -> dict[str, str]:
    return {s["id"]: s["evidence"] for s in rpc.call("routine.suggestions")["suggestions"]}


def test_meetings_days_past_the_briefs_window_earn_week_ahead(
    rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.calendar(MAYA).add(
        meeting(clock, "e1", "Lumen intro", 3, "noor@lumen.example"),
        meeting(clock, "e2", "Harbor demo", 4, "theo@harbor.example"),
        meeting(clock, "e3", "Partner call", 6, "jo@fieldline.example"),
        meeting(clock, "e4", "Next month's call", 20, "noor@lumen.example"),
    )

    assert offered(rpc)["week-ahead"] == (
        "You have 3 meetings with people outside your company in the next 7 days, the first with"
        " noor@lumen.example on Monday at 3 pm (Lumen intro), then theo@harbor.example and"
        " jo@fieldline.example."
    )


def test_a_quiet_week_on_the_calendar_offers_no_week_ahead(
    rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.calendar(MAYA).add(
        meeting(clock, "e1", "Lumen intro", 3, "noor@lumen.example"),
        meeting(clock, "e2", "Team standup", 4, "ana@northwind.io"),
    )

    assert "week-ahead" not in offered(rpc)
    assert week_listings(fake_google) == 1


def test_the_calendar_is_listed_again_only_after_an_hour(
    rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.calendar(MAYA).add(
        meeting(clock, "e1", "Lumen intro", 3, "noor@lumen.example"),
        meeting(clock, "e2", "Harbor demo", 4, "theo@harbor.example"),
    )
    assert "week-ahead" not in offered(rpc)

    fake_google.calendar(MAYA).add(meeting(clock, "e3", "Partner call", 6, "jo@fieldline.example"))
    clock.now += timedelta(minutes=59)
    assert "week-ahead" not in offered(rpc)

    clock.now += timedelta(minutes=2)
    assert "3 meetings" in offered(rpc)["week-ahead"]
    assert week_listings(fake_google) == 2
