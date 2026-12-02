"""pages.changed for the calendar: a meeting added names it, a calendar looked at unchanged
names nothing, and the calendar is looked at on its own slower cadence."""

from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.page_change_cases import (
    ADDRESS,
    calendar_looked,
    meeting,
    named_since,
    with_calendar,
)
from tests.api.page_change_cases import app_options as app_options
from tests.api.page_change_cases import looks_often as looks_often
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.waits import quiet_for, until


def test_a_meeting_added_names_the_calendar(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock, looks_often: None
) -> None:
    with_calendar(rpc, browser, fake_google)

    fake_google.calendar(ADDRESS).add(meeting(clock, "Buyer call"))

    assert until(named_since(rpc, "calendar"))


def test_a_calendar_looked_at_unchanged_names_nothing(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock, looks_often: None
) -> None:
    fake_google.calendar(ADDRESS).add(meeting(clock, "Buyer call"))
    with_calendar(rpc, browser, fake_google)
    looked = calendar_looked(fake_google)

    assert quiet_for(2.5, named_since(rpc, "calendar"))
    assert calendar_looked(fake_google) > looked


def test_the_calendar_is_looked_at_on_its_own_slower_cadence(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    rpc.event()
    connect_google(rpc, browser, fake_google, ADDRESS)

    assert quiet_for(2.5, lambda: calendar_looked(fake_google) > 1)
