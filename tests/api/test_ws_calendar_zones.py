"""Calendar time zones in chat: a time stated in a named zone, each event's and calendar's own
zone shown beside the user's, every time on a card naming its zone, the calendar's zone kept for
the [Now: …] line, and free time kept to the working hours the calendar gives."""

from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_ws_calendar import REP, card_of, run_tool, utc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_calendar import Event
from tests.fakes.reviewer import hold_what_reaches_people

type Json = dict[str, Any]

LA = "America/Los_Angeles"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    # The live case of 2026-10-24: the computer on New York time, the calendar on Pacific.
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, REP)


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds each invitation here on its card, whose times these tests read."""
    hold_what_reaches_people(fake_openai)


def test_a_time_stated_in_a_named_zone_is_booked_at_that_zones_time(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Welcome",
            "start": "2026-11-02T09:15:00",
            "end": "2026-11-02T09:45:00",
            "timezone": LA,
        },
    )

    assert "error" not in result
    [change] = fake_google.calendar(REP).changes
    assert change.body["start"] == {"dateTime": "2026-11-02T09:15:00-08:00"}
    assert change.body["end"] == {"dateTime": "2026-11-02T09:45:00-08:00"}


def test_a_name_that_is_no_zone_is_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Welcome",
            "start": "2026-11-02T09:15:00",
            "end": "2026-11-02T09:45:00",
            "timezone": "Pacific",
        },
    )

    assert result == {"error": "'Pacific' isn't a time zone; name one such as America/New_York."}


def test_events_asked_for_in_a_named_zone_are_listed_in_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(Event("e1", "Welcome", utc(9, 16, 15), utc(9, 16, 45)))

    result, _ = run_tool(
        fake_openai,
        rpc,
        "ListCalendarEvents",
        {"start": "2026-10-09T06:00:00", "end": "2026-10-09T10:00:00", "timezone": LA},
    )

    [event] = result["events"]
    assert (event["start"], event["end"]) == (
        "2026-10-09T09:15:00-07:00",
        "2026-10-09T09:45:00-07:00",
    )
    assert result["times_in"] == LA


def test_free_time_asked_for_in_a_named_zone_is_found_and_shown_in_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).add(Event("e1", "Welcome", utc(9, 16, 15), utc(9, 16, 45)))

    result, _ = run_tool(
        fake_openai,
        rpc,
        "FindFreeTime",
        {
            "start": "2026-10-09T09:00:00",
            "end": "2026-10-09T10:00:00",
            "duration_minutes": 15,
            "timezone": LA,
        },
    )

    assert result["free"] == [
        {"start": "2026-10-09T09:00:00-07:00", "end": "2026-10-09T09:15:00-07:00"},
        {"start": "2026-10-09T09:45:00-07:00", "end": "2026-10-09T10:00:00-07:00"},
    ]
    assert result["times_in"] == LA


def test_an_events_own_zone_and_its_calendars_are_shown_beside_the_users(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    calendar = fake_google.calendar(REP)
    calendar.zone = LA
    calendar.add(
        Event("e1", "Welcome", utc(9, 16, 15), utc(9, 16, 45)),
        Event("e2", "London sync", utc(9, 17), utc(9, 17, 30), zone="Europe/London"),
        Event("e3", "East call", utc(9, 18), utc(9, 18, 30), zone="America/New_York"),
    )

    result, _ = run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"}
    )

    welcome, london, east = result["events"]
    assert (welcome["start"], welcome["in_its_zone"]) == (
        "2026-10-09T12:15:00-04:00",
        {"zone": LA, "start": "2026-10-09T09:15:00-07:00", "end": "2026-10-09T09:45:00-07:00"},
    )
    assert london["in_its_zone"] == {
        "zone": "Europe/London",
        "start": "2026-10-09T18:00:00+01:00",
        "end": "2026-10-09T18:30:00+01:00",
    }
    # Set in the user's own zone, its times need nothing beside them.
    assert "in_its_zone" not in east
    assert result["times_in"] == "America/New_York"


def test_reading_the_calendar_keeps_its_zone_for_the_now_line(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    fake_google.calendar(REP).zone = LA

    run_tool(fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"})

    zone = config.calendar_timezone()
    assert zone is not None and zone.key == LA
    # The user's clock stays the computer's.
    rep_zone = config.rep_timezone()
    assert rep_zone is not None and rep_zone.key == "America/New_York"


def test_disconnecting_the_calendars_account_forgets_its_zone(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, connected: str
) -> None:
    fake_google.calendar(REP).zone = LA
    run_tool(fake_openai, rpc, "ListCalendarEvents", {"start": "2026-10-09", "end": "2026-10-10"})

    rpc.call("connection.remove", {"connection_id": connected})

    # The [Now: …] line never names a calendar Atlas can no longer read.
    assert config.calendar_timezone() is None


def test_a_cards_times_name_the_users_zone_and_the_one_the_time_was_stated_in(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Welcome",
            "start": "2026-11-02T09:15:00",
            "end": "2026-11-02T09:45:00",
            "attendees": ["priya@acme.com"],
            "timezone": LA,
        },
    )

    card = card_of(events)
    assert card is not None
    assert (
        card["summary"] == "Invite priya@acme.com: Welcome, Mon Nov 2, 12:15 PM EST (9:15 AM PST)"
    )
    assert (card["calendar"]["zone"], card["calendar"]["other_zone"]) == ("America/New_York", LA)


def test_moving_an_event_set_in_another_zone_names_both_zones(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    # O3 of 2026-10-24: 9:15 meant Pacific, written with no zone, read as the computer's.
    fake_google.calendar(REP).add(Event("e1", "Welcome", utc(12, 16), utc(12, 16, 30), zone=LA))

    result, _ = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {"action": "update", "event_id": "e1", "start": "2026-10-12T09:15:00"},
    )

    assert result["message"].startswith(
        "Completed: Move Welcome to Mon Oct 12, 9:15 AM EDT (6:15 AM PDT)"
    )


def test_a_card_in_the_users_own_zone_names_it_alone(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Acme pricing",
            "start": "2026-10-13T15:00:00",
            "end": "2026-10-13T15:30:00",
            "attendees": ["priya@acme.com"],
        },
    )

    card = card_of(events)
    assert card is not None
    assert card["summary"] == "Invite priya@acme.com: Acme pricing, Tue Oct 13, 3:00 PM EDT"
    assert (card["calendar"]["zone"], card["calendar"]["other_zone"]) == ("America/New_York", None)


def test_a_new_events_card_names_the_calendars_zone_when_it_keeps_another_clock(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    config.save_calendar_timezone(LA)

    _, events = run_tool(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Acme pricing",
            "start": "2026-10-13T15:00:00",
            "end": "2026-10-13T15:30:00",
            "attendees": ["priya@acme.com"],
        },
    )

    card = card_of(events)
    assert card is not None
    assert card["summary"] == (
        "Invite priya@acme.com: Acme pricing, Tue Oct 13, 3:00 PM EDT (12:00 PM PDT)"
    )


def test_each_zone_whose_clock_changes_says_when_it_last_did_and_next_will(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    # The live case of 2026-11-03: a user in Kolkata, a daily call set on New York time two days
    # after New York's clocks went back (Sunday 1 November), which the chat said was still to come.
    config.save_rep_timezone("Asia/Kolkata")
    clock.now = datetime(2026, 11, 3, 14, 0, tzinfo=UTC)
    fake_google.calendar(REP).add(
        Event(
            "e1",
            "Daily Catch-Up",
            datetime(2026, 11, 3, 17, 0, tzinfo=UTC),
            datetime(2026, 11, 3, 18, 0, tzinfo=UTC),
            zone="America/New_York",
        )
    )

    result, _ = run_tool(
        fake_openai, rpc, "ListCalendarEvents", {"start": "2026-11-03", "end": "2026-11-10"}
    )

    [call] = result["events"]
    assert call["start"] == "2026-11-03T22:30:00+05:30"
    assert call["in_its_zone"]["start"] == "2026-11-03T12:00:00-05:00"
    # Kolkata keeps one clock all year, so only New York's changes are given.
    assert result["clock_changes"] == [
        {
            "zone": "America/New_York",
            "now": "UTC-05:00 (EST)",
            "last_change": {"on": "Sunday 2026-11-01", "was": "UTC-04:00 (EDT)"},
            "next_change": {"on": "Sunday 2027-03-14", "to": "UTC-04:00 (EDT)"},
        }
    ]
