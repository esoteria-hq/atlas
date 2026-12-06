"""What runs in the user's next days, as Routines' Coming up and its summary line show it: each on
routine's scheduled runs, each morning brief, and each pre-meeting brief when the brief loop writes
it (`brief_delivery.pre_brief_at`), the meetings read from the selected calendar as the loop reads
them. A routine an app's event starts is left out: it has no time to put under a day."""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from atlas import config
from atlas.api import calendar_ahead
from atlas.api.brief_delivery import FIRST_AHEAD, morning_slot, pre_brief_at
from atlas.api.contracts.routines import (
    RoutineUpcomingParams,
    RoutineUpcomingResult,
    UpcomingDay,
    UpcomingMeeting,
    UpcomingRun,
)
from atlas.proactive.schedules import clock_zone, next_run
from atlas.store import brief_notes, briefs, meetings, routine_stuck, routines

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

# The most runs of one routine a day lists: a routine that runs more often is named in the day's
# `more_of`, so one every few minutes neither buries the day nor takes seconds to list.
RUNS_A_DAY = 4
# How long Coming up reuses a listing of the calendar while the meetings Atlas keeps for its days
# stay as it left them: the page reads it at each visit, each time Atlas says what it shows
# changed, and as the pointer comes to Routines in the rail.
CALENDAR_LISTED_FOR_SECONDS = 300.0
# How long a read waits on that listing before it says the calendar unread, as suggestions wait.
CALENDAR_WITHIN_SECONDS = 5.0
# The most days a read lists (`RoutineUpcomingParams.days`).
MOST_DAYS = 14


async def upcoming(
    connection: RpcConnection, params: RoutineUpcomingParams
) -> RoutineUpcomingResult:
    database = connection.database
    clock = connection.accounts.clock
    now = clock()
    zone = ZoneInfo(clock_zone(None))
    today = now.astimezone(zone).date()
    end = datetime.combine(today + timedelta(days=params.days), time(), zone)
    scheduled, more_of = _scheduled(database, now.timestamp(), end.timestamp(), zone)
    briefs = await _pre_briefs(connection, now, end)
    found = [*scheduled, *_mornings(database, now, end), *(briefs or [])]
    return RoutineUpcomingResult(
        timezone=zone.key, days=_by_day(found, more_of, zone), calendar_unread=briefs is None
    )


def rests_on(database: sqlite3.Connection, now: datetime) -> object:
    """What Coming up's answer rests on but the calendar's live answer, as pages.changed watches
    it (`upcoming`): the runs of the user's routines and the morning briefs to come, whether
    pre-meeting briefs are on, their lead and which meetings get one, and the meetings Atlas keeps
    from the calendar for the days ahead with the pre-meeting brief written of each. Every
    listing of the calendar keeps its meetings (the Calendar's look, the brief loop's, Coming
    up's own), so a meeting added or moved changes them."""
    zone = ZoneInfo(clock_zone(None))
    end = datetime.combine(now.astimezone(zone).date() + timedelta(days=MOST_DAYS), time(), zone)
    pre = routines.find(database, "brief:pre")
    kept = meetings.kept_between(database, now.timestamp(), end.timestamp() + FIRST_AHEAD)
    return (
        _scheduled(database, now.timestamp(), end.timestamp(), zone),
        list(_mornings(database, now, end)),
        bool(pre and pre.enabled and not pre.deleted),
        config.brief_pre_lead(),
        brief_notes.meetings(database, "pre"),
        kept,
        [briefs.newest_pre(database, meeting_id) for meeting_id, _ in kept],
    )


def _scheduled(
    database: sqlite3.Connection, now: float, end: float, zone: ZoneInfo
) -> tuple[list[UpcomingRun], dict[str, list[str]]]:
    """Each run of the user's routines that are on, from the next one the scheduler holds, until
    `end` or the routine's own end date, `RUNS_A_DAY` a day at most; and by the user's date, the
    routines that run more often that day. A stuck routine starts none until it is fixed."""
    found: list[UpcomingRun] = []
    more_of: dict[str, list[str]] = {}
    for routine in routines.users_routines(database):
        if not routine.enabled or routine.next_at is None:
            continue
        if routine_stuck.find(database, routine.id):
            continue
        until = end if routine.ends_at is None else min(end, routine.ends_at)
        at, listed = routine.next_at, Counter[str]()
        while at < until:
            day = datetime.fromtimestamp(at, zone).date()
            if listed[day.isoformat()] == RUNS_A_DAY:
                more_of.setdefault(day.isoformat(), []).append(routine.id)
                at = datetime.combine(day + timedelta(days=1), time(), zone).timestamp() - 1
            elif at >= now:
                listed[day.isoformat()] += 1
                found.append(
                    UpcomingRun(at=at, routine_id=routine.id, name=routine.name, kind="routine")
                )
            if not routine.schedule:
                break
            at = next_run(routine.schedule, routine.timezone, at)
    return found, more_of


def _mornings(database: sqlite3.Connection, now: datetime, end: datetime) -> Iterator[UpcomingRun]:
    zone = config.rep_timezone()
    routine = routines.find(database, "brief:morning")
    if zone is None or routine is None or not routine.enabled or routine.deleted:
        return
    day = now.astimezone(zone).date()
    while (slot := morning_slot(day, zone)) < end:
        if slot >= now:
            yield UpcomingRun(
                at=slot.timestamp(), routine_id=routine.id, name=routine.name, kind="morning"
            )
        day += timedelta(days=1)


async def _pre_briefs(
    connection: RpcConnection, now: datetime, end: datetime
) -> list[UpcomingRun] | None:
    """Each meeting's brief that comes before `end`, from the calendar's listing of the days ahead
    (`calendar_ahead`), which reaches past it, as a meeting just after it may have its brief the
    day before. One whose time has come but isn't written yet is being written now. None when the
    selected calendar couldn't be read, or wasn't by `CALENDAR_WITHIN_SECONDS`."""
    database = connection.database
    routine = routines.find(database, "brief:pre")
    if routine is None or not routine.enabled or routine.deleted:
        return []
    listed = await calendar_ahead.ahead(
        connection,
        fresh_for=CALENDAR_LISTED_FOR_SECONDS,
        within=CALENDAR_WITHIN_SECONDS,
        as_kept=True,
    )
    if listed is None or listed.calendar_problem:
        return None
    lead = config.brief_pre_lead()
    found: list[UpcomingRun] = []
    for meeting in listed.meetings:
        due = pre_brief_at(database, meeting, lead) if meeting.start > now else None
        if due is not None and due < end:
            found.append(
                UpcomingRun(
                    at=max(due, now).timestamp(),
                    routine_id=routine.id,
                    name=routine.name,
                    kind="pre_meeting",
                    meeting=UpcomingMeeting(id=meeting.id, title=meeting.title),
                )
            )
    return found


def _by_day(
    found: list[UpcomingRun], more_of: dict[str, list[str]], zone: ZoneInfo
) -> list[UpcomingDay]:
    days: dict[str, UpcomingDay] = {}
    for run in sorted(found, key=lambda r: (r.at, r.name)):
        date = datetime.fromtimestamp(run.at, zone).date().isoformat()
        days.setdefault(date, UpcomingDay(date=date, runs=[], more_of=more_of.get(date, [])))
        days[date].runs.append(run)
    return list(days.values())
