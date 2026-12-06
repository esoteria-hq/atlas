"""Routine suggestions' evidence over the calendar Atlas read (the `meetings` it keeps, which
`routine.suggestions` lists seven days ahead first): the coming week's meetings with people
outside the user's company (Operations' Week ahead, and Brief before every external meeting while
pre-meeting briefs are off) and a one-on-one with a colleague (Manager 1:1 prep)."""

import datetime
import json
import sqlite3
from dataclasses import dataclass
from typing import Any, cast

from atlas.config import rep_timezone
from atlas.store import routines
from atlas.store.rolodex_page_index import IndexedPage
from atlas.store.rolodex_people import outside, page_for_address, rep_addresses
from atlas.store.routine_suggestion_found import (
    Found,
    counted,
    listed,
    named_at_work,
    people_worth,
    subjects_of,
    user_day,
)

_DAY = 86_400.0
# The days ahead the calendar's meetings count over: the coming week.
MEETINGS_AHEAD_DAYS = 7
# Outside meetings in the coming week: fewer than this is no week to plan.
_WEEK_AT_LEAST = 3


@dataclass(frozen=True)
class _Ahead:
    """A meeting on the calendar Atlas read in the coming week: its start, title, guests'
    addresses and what the calendar calls each guest it names, by address."""

    start: float
    title: str
    attendees: list[str]
    names: dict[str, str]

    def called(self, guest: str, page: IndexedPage | None) -> str:
        """A guest by their Rolodex page's name, else the calendar's, else their address."""
        return page.name if page else self.names.get(guest) or guest


@dataclass(frozen=True)
class _Outside:
    """A meeting ahead with someone outside the user's company: the guest it is named by (the
    first outside with a Rolodex page, else the first outside), what they are called and that
    page."""

    start: float
    title: str
    who: str
    page: IndexedPage | None


def week_ahead(database: sqlite3.Connection, now: float) -> Found | None:
    """`_WEEK_AT_LEAST` or more meetings with people outside the user's company in the coming
    week: how many, the first one's guest and when, the next two guests and how many more people,
    and the largest deal any of them is on."""
    coming = _outside_ahead(database, now)
    if len(coming) < _WEEK_AT_LEAST:
        return None
    then = list(dict.fromkeys(m.who for m in coming[1:] if m.who != coming[0].who))
    more = len(then) - len(then[:2])
    after = [*then[:2], *([counted(more, "more", "more")] if more else [])]
    pages = [m.page for m in coming if m.page]
    return Found(
        f"You have {len(coming)} meetings with people outside your company in the next"
        f" {MEETINGS_AHEAD_DAYS} days, the first with {_first(coming[0], now)}"
        + (f", then {listed(after)}" if after else "")
        + ".",
        subjects_of(pages),
        people_worth(pages),
    )


def brief_before_meetings(database: sqlite3.Connection, now: float) -> Found | None:
    """Pre-meeting briefs switched off while meetings with people outside the user's company are
    on the calendar Atlas read for the coming week: how many, the first one's guest and when, and
    the largest deal their guests are on."""
    brief = routines.find(database, "brief:pre")
    if brief is None or (brief.enabled and not brief.deleted):
        return None
    coming = _outside_ahead(database, now)
    if not coming:
        return None
    pages = [m.page for m in coming if m.page]
    return Found(
        "Pre-meeting briefs are off, and you have "
        + counted(len(coming), "meeting", "meetings")
        + f" with people outside your company in the next {MEETINGS_AHEAD_DAYS} days, "
        + ("with " if len(coming) == 1 else "the first with ")
        + _first(coming[0], now)
        + ".",
        subjects_of(pages),
        people_worth(pages),
    )


def _outside_ahead(database: sqlite3.Connection, now: float) -> list[_Outside]:
    """The coming week's meetings with anyone outside the user's company, soonest first."""
    own = rep_addresses(database)
    found: list[_Outside] = []
    for meeting in sorted(_meetings_ahead(database, now), key=lambda m: (m.start, m.title)):
        guests = [(a, page_for_address(a)) for a in meeting.attendees if outside(a, own)]
        if guests:
            guest, page = next(((a, p) for a, p in guests if p), guests[0])
            found.append(_Outside(meeting.start, meeting.title, meeting.called(guest, page), page))
    return found


def _first(meeting: _Outside, now: float) -> str:
    """The meeting's guest with their company, when it starts and its title: "Priya Shah at Acme
    tomorrow at 3 pm (Acme pilot sync)"."""
    who = named_at_work(meeting.page) if meeting.page else meeting.who
    about = f" ({meeting.title})" if meeting.title else ""
    return f"{who} {_when(meeting.start, now)}{about}"


def _when(start: float, now: float) -> str:
    """When a meeting this week starts, on the user's clock: "tomorrow at 3 pm", "on Tuesday at
    10:30 am"."""
    at = datetime.datetime.fromtimestamp(start, rep_timezone() or datetime.UTC)
    days = (at.date() - user_day(now)).days
    day = "today" if days == 0 else "tomorrow" if days == 1 else f"on {at:%A}"
    hour = f"{at.hour % 12 or 12}" + (f":{at.minute:02d}" if at.minute else "")
    return f"{day} at {hour} {'am' if at.hour < 12 else 'pm'}"


def manager_one_on_one_prep(database: sqlite3.Connection, now: float) -> Found | None:
    """A meeting this week, on the calendar Atlas read, with one person from the user's own
    company: perhaps their manager, which a run judges from the user's work. No money: it is a
    colleague's."""
    own = rep_addresses(database)
    coming: list[tuple[_Ahead, str]] = []
    for meeting in _meetings_ahead(database, now):
        others = [a for a in meeting.attendees if a.strip().lower() not in own]
        if len(others) == 1 and not outside(others[0], own):
            coming.append((meeting, others[0]))
    if not coming:
        return None
    meeting, colleague = min(coming, key=lambda each: (each[0].start, each[0].title, each[1]))
    page = page_for_address(colleague)
    about = f" ({meeting.title})" if meeting.title else ""
    return Found(
        f"You have a one-on-one with {meeting.called(colleague, page)} from your company"
        f" this week{about}.",
        subjects_of([page] if page else []),
    )


def _meetings_ahead(database: sqlite3.Connection, now: float) -> list[_Ahead]:
    """The meetings on the calendar Atlas read in the coming week, not declined and not all
    day."""
    found: list[_Ahead] = []
    for (snapshot,) in database.execute(
        "SELECT snapshot FROM meetings WHERE connection_id IS NOT NULL"
    ):
        meeting = cast("dict[str, Any]", json.loads(snapshot))
        start = _start(meeting)
        if (
            start is None
            or not now < start <= now + MEETINGS_AHEAD_DAYS * _DAY
            or meeting.get("declined")
            or meeting.get("all_day")
        ):
            continue
        attendees = cast("list[object]", meeting.get("attendees") or [])
        names = cast("dict[str, object]", meeting.get("guest_names") or {})
        found.append(
            _Ahead(
                start,
                str(meeting.get("title") or ""),
                [str(a) for a in attendees],
                {str(a): str(name) for a, name in names.items()},
            )
        )
    return found


def _start(meeting: dict[str, Any]) -> float | None:
    try:
        return datetime.datetime.fromisoformat(str(meeting.get("start"))).timestamp()
    except ValueError:
        return None
