"""Routine suggestions' evidence over the calendar Atlas read (the `meetings` it keeps): meetings
with people outside the user's company while pre-meeting briefs are off (Operations' Brief before
every external meeting) and a one-on-one with a colleague (Manager 1:1 prep)."""

import datetime
import json
import sqlite3
from typing import Any, cast

from atlas.store import routines
from atlas.store.rolodex_people import outside, page_for_address, rep_addresses
from atlas.store.routine_suggestion_found import Found, counted, people_worth, subjects_of

_DAY = 86_400.0
# Meetings this far ahead count towards briefing before them.
_MEETINGS_AHEAD_DAYS = 7


def brief_before_meetings(database: sqlite3.Connection, now: float) -> Found | None:
    """Pre-meeting briefs switched off while meetings with people outside the user's company are
    on the calendar Atlas read this week; the first one's guest is named, with their deal."""
    brief = routines.find(database, "brief:pre")
    if brief is None or (brief.enabled and not brief.deleted):
        return None
    own = rep_addresses(database)
    coming: list[tuple[float, str, str]] = []
    for start, title, attendees in _meetings_ahead(database, now):
        guests = [a for a in attendees if outside(a, own)]
        if guests:
            coming.append((start, title, guests[0]))
    if not coming:
        return None
    _, title, guest = min(coming)
    page = page_for_address(guest)
    about = f" ({title})" if title else ""
    guests = [page] if page else []
    return Found(
        "Pre-meeting briefs are off, and you have "
        + counted(len(coming), "meeting", "meetings")
        + " with people outside your company this week, the first with"
        + f" {page.name if page else guest}{about}.",
        subjects_of(guests),
        people_worth(guests),
    )


def manager_one_on_one_prep(database: sqlite3.Connection, now: float) -> Found | None:
    """A meeting this week, on the calendar Atlas read, with one person from the user's own
    company: perhaps their manager, which a run judges from the user's work. No money: it is a
    colleague's."""
    own = rep_addresses(database)
    coming: list[tuple[float, str, str]] = []
    for start, title, attendees in _meetings_ahead(database, now):
        others = [a for a in attendees if a.strip().lower() not in own]
        if len(others) == 1 and not outside(others[0], own):
            coming.append((start, title, others[0]))
    if not coming:
        return None
    _, title, colleague = min(coming)
    page = page_for_address(colleague)
    about = f" ({title})" if title else ""
    return Found(
        f"You have a one-on-one with {page.name if page else colleague} from your company"
        f" this week{about}.",
        subjects_of([page] if page else []),
    )


def _meetings_ahead(database: sqlite3.Connection, now: float) -> list[tuple[float, str, list[str]]]:
    """The meetings on the calendar Atlas read in the coming week, not declined and not all day:
    each one's start, title and attendees."""
    found: list[tuple[float, str, list[str]]] = []
    for (snapshot,) in database.execute(
        "SELECT snapshot FROM meetings WHERE connection_id IS NOT NULL"
    ):
        meeting = cast("dict[str, Any]", json.loads(snapshot))
        start = _start(meeting)
        if (
            start is None
            or not now < start <= now + _MEETINGS_AHEAD_DAYS * _DAY
            or meeting.get("declined")
            or meeting.get("all_day")
        ):
            continue
        attendees = cast("list[object]", meeting.get("attendees") or [])
        found.append((start, str(meeting.get("title") or ""), [str(a) for a in attendees]))
    return found


def _start(meeting: dict[str, Any]) -> float | None:
    try:
        return datetime.datetime.fromisoformat(str(meeting.get("start"))).timestamp()
    except ValueError:
        return None
