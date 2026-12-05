"""What the user was shown and picked of Atlas's suggestions, by the place they were shown in,
and what that record says: the suggestions ignored in a place (`IGNORED`) and those the user
picked lately anywhere."""

import datetime
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.store import day_starters, page_suggestions
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.store.page_suggestions import said

type PickedBy = Literal["click", "voice"]

_DAY = 86400


@dataclass(frozen=True)
class Place:
    kind: str
    id: str = ""


STARTERS = Place("starters")


@dataclass(frozen=True)
class IgnoredRule:
    days: int
    within_days: int
    for_days: int


IGNORED = IgnoredRule(days=3, within_days=14, for_days=14)
PICKED_WITHIN_DAYS = 14
KEPT_FOR_DAYS = 30


def shown(
    database: sqlite3.Connection, place: Place, labels: Sequence[str], *, day: str, now: float
) -> None:
    """Record the suggestions shown in a place in one visit, each once by its words; `day` is the
    user's day it is."""
    kept = {said(label): label for label in labels if said(label)}
    _record(
        database,
        [("shown", place, label, sense, None, None, day, now) for sense, label in kept.items()],
        now,
    )


def picked(
    database: sqlite3.Connection,
    place: Place,
    label: str,
    ask: str,
    how: PickedBy,
    *,
    day: str,
    now: float,
) -> None:
    _record(database, [("picked", place, label, said(label), ask, how, day, now)], now)


def _record(
    database: sqlite3.Connection,
    rows: list[tuple[str, Place, str, str, str | None, str | None, str, float]],
    now: float,
) -> None:
    with transaction(database):
        database.executemany(
            "INSERT INTO suggestion_events"
            " (event, place_kind, place_id, label, said, ask, how, day, at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (event, place.kind, place.id, label, sense, ask, how, day, at)
                for event, place, label, sense, ask, how, day, at in rows
            ],
        )
        database.execute(
            "DELETE FROM suggestion_events WHERE at < ?", (now - KEPT_FOR_DAYS * _DAY,)
        )


def ignored(database: sqlite3.Connection, place: Place, *, now: float) -> list[str]:
    """The suggestions ignored in `place` as of `now` (`IGNORED`), each by its label as last
    shown, most recently shown first: ignored from the first show on the day that made it so."""
    rows = database.execute(
        "SELECT said, label, day, at FROM suggestion_events"
        " WHERE event = 'shown' AND place_kind = ? AND place_id = ?"
        " AND said NOT IN (SELECT said FROM suggestion_events"
        "   WHERE event = 'picked' AND place_kind = ? AND place_id = ?)"
        " ORDER BY at DESC, id DESC",
        (place.kind, place.id, place.kind, place.id),
    ).fetchall()
    labels: dict[str, str] = {}
    days: dict[str, dict[str, float]] = {}
    for sense, label, day, at in rows:
        labels.setdefault(sense, label)
        days.setdefault(sense, {})[day] = at
    return [
        labels[sense]
        for sense in labels
        if (since := _ignored_since(days[sense])) is not None
        and now - since < IGNORED.for_days * _DAY
    ]


def _ignored_since(shown: dict[str, float]) -> float | None:
    days = sorted(shown)
    became = [
        days[last]
        for last in range(IGNORED.days - 1, len(days))
        if (_date(days[last]) - _date(days[last - IGNORED.days + 1])).days < IGNORED.within_days
    ]
    return shown[became[-1]] if became else None


def _date(day: str) -> datetime.date:
    return datetime.date.fromisoformat(day)


def picked_lately(database: sqlite3.Connection, *, now: float, most: int) -> list[str]:
    """The suggestions the user picked anywhere within `PICKED_WITHIN_DAYS`, newest first, each
    once by its words, as it was labelled when picked; `most` at most."""
    rows = database.execute(
        "SELECT said, label FROM suggestion_events WHERE event = 'picked' AND at >= ?"
        " ORDER BY at DESC, id DESC",
        (now - PICKED_WITHIN_DAYS * _DAY,),
    ).fetchall()
    labels: dict[str, str] = {}
    for sense, label in rows:
        labels.setdefault(sense, label)
    return list(labels.values())[:most]


def forget_holding(database: sqlite3.Connection, forgotten: Callable[[str], bool]) -> None:
    """A single Forget (docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md): forget
    every event whose label, ask or place holds what the user forgot (`forgotten`), and the kept
    starters and page suggestions, which may name it."""
    rows = database.execute("SELECT id, place_id, label, ask FROM suggestion_events").fetchall()
    gone = [(row[0],) for row in rows if any(forgotten(str(text or "")) for text in row[1:])]
    with transaction(database):
        database.executemany("DELETE FROM suggestion_events WHERE id = ?", gone)
    day_starters.forget_all(database)
    page_suggestions.forget_all(database)


def forget_all(database: sqlite3.Connection) -> None:
    """Forget what the user was shown and picked: the user's Forget everything."""
    with transaction(database):
        database.execute("DELETE FROM suggestion_events")


FORGETTING = (
    Step(
        "suggestions shown and picked",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_all(forgetting.database),
    ),
)
