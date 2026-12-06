"""Routine suggestions over the calendar Atlas read: Week ahead while the next seven days hold
meetings with people outside the user's company, and Brief before every external meeting while
pre-meeting briefs are off; each names the first guests, when the first meeting is and the
largest deal they are on."""

import sqlite3

from atlas import config
from atlas.store.connections import save_connection
from atlas.store.routines import save as save_routine
from tests.store.rolodex_page_records import company, keep, person
from tests.store.test_routine_suggestions import (
    DAY,
    NOW,
    at_stake,
    found,
    named,
    on_the_calendar,
    priced,
    shown,
)


def maya(database: sqlite3.Connection) -> None:
    """Maya's Google is connected: northwind.io is her company."""
    save_connection(
        database, provider="google", address="maya@northwind.io", name="Maya", scopes=(), now=0
    )


def a_week_of_outside_meetings(database: sqlite3.Connection) -> None:
    keep(
        person("Priya Shah", "priya@acme.com", company="companies/acme"),
        company("Acme", deals=[priced("Acme pilot", "meeting", 30_000, "people/priya-shah")]),
        person("Marcus Webb", "marcus@globex.com"),
        person("Ana Ito", "ana@northwind.io"),
    )
    maya(database)
    on_the_calendar(
        database, "Team standup", NOW + DAY / 2, "maya@northwind.io", "ana@northwind.io"
    )
    on_the_calendar(database, "Acme pilot sync", NOW + DAY, "maya@northwind.io", "priya@acme.com")
    on_the_calendar(database, "Globex review", NOW + 2 * DAY + 1800, "marcus@globex.com")
    on_the_calendar(database, "Intro call", NOW + 4 * DAY, "lena@ortiz.example")
    on_the_calendar(database, "Acme check-in", NOW + 6 * DAY, "priya@acme.com")
    on_the_calendar(database, "Next month's call", NOW + 20 * DAY, "priya@acme.com")


def test_week_ahead_counts_the_outside_meetings_and_names_the_first(
    database: sqlite3.Connection,
) -> None:
    a_week_of_outside_meetings(database)

    assert shown(database)["week-ahead"] == (
        "You have 4 meetings with people outside your company in the next 7 days, the first with"
        " Priya Shah at Acme tomorrow at 3 pm (Acme pilot sync), then Marcus Webb and"
        " lena@ortiz.example."
    ), "Priya's second meeting is no one more"
    week = found(database, "week-ahead")
    assert named(week) == [
        ("Priya Shah", "people/priya-shah.md"),
        ("Marcus Webb", "people/marcus-webb.md"),
    ]
    assert at_stake(week) == ("grow", 3_000_000, "USD")


def test_week_ahead_counts_the_more_people_not_the_more_meetings(
    database: sqlite3.Connection,
) -> None:
    a_week_of_outside_meetings(database)
    on_the_calendar(database, "Globex follow-up", NOW + 3 * DAY, "marcus@globex.com")
    on_the_calendar(database, "Initech intro", NOW + 5 * DAY, "sam@initech.example")

    assert shown(database)["week-ahead"].endswith(
        "then Marcus Webb, lena@ortiz.example and 1 more."
    ), "Sam is the one more; Marcus's and Priya's second meetings are no one more"


def test_the_first_meetings_time_is_the_users_own(database: sqlite3.Connection) -> None:
    config.save_rep_timezone("America/New_York")
    a_week_of_outside_meetings(database)

    assert "tomorrow at 11 am (Acme pilot sync)" in shown(database)["week-ahead"]


def test_week_ahead_needs_three_outside_meetings(database: sqlite3.Connection) -> None:
    maya(database)
    on_the_calendar(database, "Acme pilot sync", NOW + DAY, "priya@acme.com")
    on_the_calendar(database, "Globex review", NOW + 2 * DAY, "marcus@globex.com")
    on_the_calendar(database, "Team standup", NOW + 3 * DAY, "ana@northwind.io")

    assert "week-ahead" not in shown(database)


def test_brief_before_meetings_names_the_first_three_guests(
    database: sqlite3.Connection,
) -> None:
    a_week_of_outside_meetings(database)
    save_routine(
        database, routine_id="brief:pre", name="Pre-meeting brief", instruction="Brief",
        schedule=None, timezone="UTC", enabled=False, next_at=None, now=NOW,
    )  # fmt: skip

    brief = found(database, "brief-before-meetings")

    assert brief.evidence == (
        "Pre-meeting briefs are off, and you have 4 meetings with people outside your company in"
        " the next 7 days, the first with Priya Shah at Acme tomorrow at 3 pm (Acme pilot sync)."
    )
    assert named(brief) == [
        ("Priya Shah", "people/priya-shah.md"),
        ("Marcus Webb", "people/marcus-webb.md"),
    ]
