"""What the user was shown and picked of Atlas's suggestions, and which of them count as ignored in
a place: shown there on three different days of the user's within 14 days and never picked
there, matched by the label as said."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from atlas.store import suggestion_events
from atlas.store.db import connect
from atlas.store.suggestion_events import Place

NOW = datetime(2026, 11, 18, 10, tzinfo=UTC)
DANA = Place("rolodex", "people/dana-kim.md")
CALENDAR = Place("calendar", "November 2026")
NUDGE = "Nudge Dana about the Keel renewal"


@pytest.fixture
def database(isolated_home: Path) -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        yield opened


def shown_on(database: sqlite3.Connection, place: Place, days_ago: float, *labels: str) -> None:
    at = NOW - timedelta(days=days_ago)
    suggestion_events.shown(
        database, place, list(labels), day=at.date().isoformat(), now=at.timestamp()
    )


def ignored(database: sqlite3.Connection, place: Place) -> list[str]:
    return suggestion_events.ignored(database, place, now=NOW.timestamp())


def test_shown_on_three_different_days_and_never_picked_is_ignored_in_that_place(
    database: sqlite3.Connection,
) -> None:
    for days_ago in (5, 3, 1):
        shown_on(database, DANA, days_ago, NUDGE, "Look up Keel Marine")
    shown_on(database, DANA, 0, "Look up Keel Marine")

    assert sorted(ignored(database, DANA)) == ["Look up Keel Marine", NUDGE]
    assert ignored(database, CALENDAR) == []


def test_two_days_are_not_enough(database: sqlite3.Connection) -> None:
    shown_on(database, DANA, 3, NUDGE)
    shown_on(database, DANA, 1, NUDGE)

    assert ignored(database, DANA) == []


def test_shown_twice_on_one_day_counts_once(database: sqlite3.Connection) -> None:
    shown_on(database, DANA, 2, NUDGE)
    shown_on(database, DANA, 1.9, NUDGE)
    shown_on(database, DANA, 1, NUDGE)

    assert len({(NOW - timedelta(days=d)).date() for d in (2, 1.9)}) == 1
    assert ignored(database, DANA) == []


def test_a_label_said_the_same_is_the_same_suggestion(database: sqlite3.Connection) -> None:
    shown_on(database, DANA, 3, "Nudge Dana about the Keel renewal.")
    shown_on(database, DANA, 2, "nudge dana, about the keel renewal")
    shown_on(database, DANA, 1, NUDGE)

    assert ignored(database, DANA) == [NUDGE]


def test_a_pick_there_stops_it_being_ignored(database: sqlite3.Connection) -> None:
    for days_ago in (5, 3, 1):
        shown_on(database, DANA, days_ago, NUDGE)
    at = NOW - timedelta(days=4)
    suggestion_events.picked(
        database,
        DANA,
        "nudge Dana about the Keel renewal",
        "Draft a nudge to Dana.",
        "voice",
        day=at.date().isoformat(),
        now=at.timestamp(),
    )

    assert ignored(database, DANA) == []


def test_shows_older_than_the_window_do_not_count(database: sqlite3.Connection) -> None:
    for days_ago in (20, 15, 1):
        shown_on(database, DANA, days_ago, NUDGE)

    assert ignored(database, DANA) == []


def test_ignored_lasts_fourteen_days_from_the_day_it_became_ignored(
    database: sqlite3.Connection,
) -> None:
    for days_ago in (25, 24, 13):
        shown_on(database, DANA, days_ago, NUDGE)
    for days_ago in (30, 29, 15):
        shown_on(database, DANA, days_ago, "Look up Keel Marine")

    assert ignored(database, DANA) == [NUDGE]


def test_picked_lately_is_the_newest_picks_anywhere_each_once(
    database: sqlite3.Connection,
) -> None:
    def pick(place: Place, label: str, days_ago: float) -> None:
        at = NOW - timedelta(days=days_ago)
        suggestion_events.picked(
            database,
            place,
            label,
            f"{label}.",
            "click",
            day=at.date().isoformat(),
            now=at.timestamp(),
        )

    pick(DANA, "Too old to count", 20)
    pick(DANA, NUDGE, 3)
    pick(CALENDAR, "What's on today?", 2)
    pick(CALENDAR, "nudge Dana about the Keel renewal!", 1)

    assert suggestion_events.picked_lately(database, now=NOW.timestamp(), most=5) == [
        "nudge Dana about the Keel renewal!",
        "What's on today?",
    ]


def test_old_events_go_as_new_ones_come_and_forget_everything_takes_them_all(
    database: sqlite3.Connection,
) -> None:
    shown_on(database, DANA, 40, NUDGE)
    shown_on(database, DANA, 1, NUDGE)

    assert count(database) == 1

    suggestion_events.forget_all(database)
    assert count(database) == 0


def count(database: sqlite3.Connection) -> int:
    return database.execute("SELECT COUNT(*) FROM suggestion_events").fetchone()[0]
