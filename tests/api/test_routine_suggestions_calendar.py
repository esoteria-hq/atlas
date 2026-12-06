"""routine.suggestions lists the connected calendar seven days ahead before it checks, at most
once an hour: meetings past the two days the pre-meeting briefs read earn Week ahead. A calendar
slow to answer holds a read no longer than its cap, and its listing goes on for the next read."""

import threading
import time
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api import routine_suggestions
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_calendar import Event
from tests.fakes.holds import Hold
from tests.store.rolodex_page_records import keep, person
from tests.waits import until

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


def test_a_guest_with_no_rolodex_page_goes_by_the_name_their_calendar_gives(
    rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.calendar(MAYA).add(
        meeting(clock, "e1", "Lumen intro", 3, "Noor Haddad <noor@lumen.example>"),
        meeting(clock, "e2", "Harbor demo", 4, "Theo Brandt <theo@harbor.example>"),
        meeting(clock, "e3", "Partner call", 6, "jo@fieldline.example"),
        meeting(clock, "e4", "Team sync", 2, "Ana Ito <ana@northwind.io>"),
    )

    assert offered(rpc)["week-ahead"] == (
        "You have 3 meetings with people outside your company in the next 7 days, the first with"
        " Noor Haddad on Monday at 3 pm (Lumen intro), then Theo Brandt and jo@fieldline.example."
    ), "an address only for a guest whose calendar gives no name"
    assert offered(rpc)["manager-one-on-one-prep"] == (
        "You have a one-on-one with Ana Ito from your company this week (Team sync)."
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


def test_a_calendar_that_cant_be_read_leaves_the_other_suggestions(
    rpc: Rpc, fake_google: FakeGoogle
) -> None:
    keep(
        person("Noor Haddad", "noor@lumen.example", last_touch="2026-10-05", waiting_on_user=True),
        person("Theo Brandt", "theo@harbor.example", last_touch="2026-10-07", waiting_on_user=True),
    )
    fake_google.revoke_sign_in(MAYA)

    assert list(offered(rpc)) == ["replies-i-owe"]
    assert week_listings(fake_google) == 1


def test_a_slow_calendar_answers_at_the_cap_and_its_one_listing_lands_for_the_next_read(
    rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routine_suggestions, "WEEK_LISTED_WITHIN_SECONDS", 0.2)
    fake_google.calendar(MAYA).add(
        meeting(clock, "e1", "Lumen intro", 3, "noor@lumen.example"),
        meeting(clock, "e2", "Harbor demo", 4, "theo@harbor.example"),
        meeting(clock, "e3", "Partner call", 6, "jo@fieldline.example"),
    )
    slow = Hold()
    fake_google.calendar_list_hold = slow

    began = time.monotonic()
    assert "week-ahead" not in offered(rpc)
    assert "week-ahead" not in offered(rpc)
    assert time.monotonic() - began < 2, "each read answers at its cap while Calendar is slow"
    slow.release()

    assert until(lambda: "week-ahead" in offered(rpc)), "the listing went on and kept the week"
    assert week_listings(fake_google) == 1, "one listing, joined by every read meanwhile"


def answered(rpc: Rpc, requests: set[int]) -> dict[int, Any]:
    """The answers to `requests`, in whatever order they come."""
    answers: dict[int, Any] = {}
    while len(answers) < len(requests):
        frame = rpc.frame()
        if frame.get("id") in requests:
            answers[frame["id"]] = frame["result"]
    return answers


def test_suggestions_and_templates_read_together_find_the_same_week(
    rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.calendar(MAYA).add(
        meeting(clock, "e1", "Lumen intro", 3, "noor@lumen.example"),
        meeting(clock, "e2", "Harbor demo", 4, "theo@harbor.example"),
        meeting(clock, "e3", "Partner call", 6, "jo@fieldline.example"),
    )
    listing = Hold()
    fake_google.calendar_list_hold = listing

    suggestions = rpc.send("routine.suggestions")
    listing.wait_reached()
    templates = rpc.send("routine.templates")
    threading.Timer(0.5, listing.release).start()

    answers = answered(rpc, {suggestions, templates})
    offered = {s["id"] for s in answers[suggestions]["suggestions"]}
    templated = {t["id"] for t in answers[templates]["templates"] if t["suggestion"]}
    assert "week-ahead" in offered
    assert "week-ahead" in templated, "the templates' read waited on the same listing"
    assert week_listings(fake_google) == 1
