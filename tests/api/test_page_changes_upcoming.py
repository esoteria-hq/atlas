"""pages.changed for Coming up (`upcoming`, routine.upcoming): a meeting the calendar's look keeps
and a routine saved each name it, and the read it is named for lists the calendar again rather
than reusing a listing from before the meeting moved."""

from datetime import timedelta

from fastapi.testclient import TestClient

from tests.api.page_change_cases import ADDRESS, meeting, named_since, settled, with_calendar
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.google_calendar import Event
from tests.waits import until


def briefs_at(rpc: Rpc) -> list[float]:
    return [
        run["at"]
        for day in rpc.call("routine.upcoming", {"days": 7})["days"]
        for run in day["runs"]
        if run["kind"] == "pre_meeting"
    ]


def test_a_meeting_added_to_the_calendar_names_coming_up(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock, looks_often: None
) -> None:
    with_calendar(rpc, browser, fake_google)

    fake_google.calendar(ADDRESS).add(meeting(clock, "Buyer call"))

    assert until(named_since(rpc, "upcoming"))


def test_a_routine_saved_names_coming_up(rpc: Rpc) -> None:
    rpc.event()
    settled(rpc)

    trigger = {"kind": "schedule", "cron": "0 9 * * *"}
    rpc.call("routine.save", {"name": "Digest", "instruction": "Digest", "trigger": trigger})

    assert until(named_since(rpc, "upcoming"))


def test_coming_up_named_after_a_meeting_moved_shows_its_brief_at_the_new_time(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock, looks_often: None
) -> None:
    rpc.call("brief.configure", {"morning": False, "pre_lead": "30_minutes"})
    start = clock.now + timedelta(days=1)
    call = Event("buyer-call", "Buyer call", start, start + timedelta(hours=1))
    call.attendees = [("priya@acme.com", "accepted")]
    fake_google.calendar(ADDRESS).add(call)
    with_calendar(rpc, browser, fake_google)
    assert briefs_at(rpc) == [(start - timedelta(minutes=30)).timestamp()]
    settled(rpc)

    call.start, call.end = start + timedelta(hours=2), start + timedelta(hours=3)
    fake_google.calendar(ADDRESS).touch("buyer-call")

    assert until(named_since(rpc, "upcoming"))
    assert briefs_at(rpc) == [(start + timedelta(minutes=90)).timestamp()]
