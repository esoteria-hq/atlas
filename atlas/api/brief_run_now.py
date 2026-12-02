"""Run it now on Atlas's own briefs: the morning brief for today, the pre-meeting brief for the
next meeting with outside guests coming up (`AHEAD`: someone neither the user, at their company,
nor a colleague by their Rolodex page), and the write-up written again for the latest recorded
meeting. With nothing to run on, the answer says so in a sentence, and names the
calendar's connector when connecting one is what it needs (shown as a Connect card). While the
brief it would start is still being written, it answers `running` and starts no second one."""

import uuid
from datetime import datetime, timedelta

from atlas.api import brief_request, calendar
from atlas.api.brief_delivery import calendar_provider
from atlas.api.brief_execution import admit
from atlas.api.contracts.briefs import BriefKind, BriefParams
from atlas.api.contracts.meetings import CalendarListParams, Meeting
from atlas.api.contracts.routines import RoutineRunResult
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.store import briefs, meetings, write_ups
from atlas.store.rolodex_people import outside, rep_addresses

AHEAD = timedelta(days=7)
NO_CALENDAR = "Connect your calendar so Atlas can find your next meeting."
NO_MEETING = f"You have no meeting with outside guests in the next {AHEAD.days} days."
NO_RECORDING = "You have no recorded meeting to write up yet."


async def run_now(agent: Agent, using: Using, kind: BriefKind) -> RoutineRunResult:
    """Start the brief `kind` names, or answer `nothing` with why. Raises ValueError for what
    admission refuses (no time zone for a morning brief, a full task queue) and for a calendar
    Atlas couldn't read."""
    now = using.clock()
    if kind == "morning":
        # Today's brief still being written, the scheduled one or an earlier Run now's, is it.
        if await brief_request.going(using, BriefParams(kind="morning")):
            return RoutineRunResult(status="running")
        started = admit(agent, using.database, "morning", now)
    elif kind == "pre":
        meeting = await _next_outside_meeting(using, now)
        if isinstance(meeting, str):
            connect = calendar_provider(using.database) if meeting == NO_CALENDAR else None
            return RoutineRunResult(status="nothing", said=meeting, connect=connect)
        # One brief per meeting: one being written is that brief; a written one is replaced.
        newest = briefs.newest_pre(using.database, meeting.id)
        if newest and newest[1]:
            return RoutineRunResult(status="running")
        started = admit(
            agent,
            using.database,
            "pre",
            now,
            meeting_id=meeting.id,
            replaces=newest[0] if newest else None,
        )
    else:
        meeting_id = meetings.latest_recorded_meeting(using.database)
        if meeting_id is None:
            return RoutineRunResult(status="nothing", said=NO_RECORDING)
        if write_ups.writing(using.database, meeting_id):
            return RoutineRunResult(status="running")
        newest = write_ups.newest_written(using.database, meeting_id)
        started = admit(
            agent,
            using.database,
            "post",
            now,
            meeting_id=meeting_id,
            occurrence="rewrite:" + uuid.uuid4().hex,
            edition="rewrite" if newest else "requested",
            replaces=newest[0] if newest else None,
        )
    return RoutineRunResult(status="started", task_id=started.task_id)


async def _next_outside_meeting(using: Using, now: datetime) -> Meeting | str:
    """The next upcoming meeting with someone outside the rep's company on it, read live from the
    selected calendar; else the sentence saying why there is none."""
    if calendar.selected(using, None) is None:
        return NO_CALENDAR
    listed = await calendar.listing(
        using, CalendarListParams(start=now, end=now + AHEAD), include_retained=False
    )
    if listed.calendar_problem:
        raise ValueError("Atlas couldn't read your calendar just now. Try again shortly.")
    rep = rep_addresses(using.database)
    return next(
        (
            m
            for m in listed.meetings
            if m.start > now
            and not m.declined
            and not m.all_day
            and any(outside(a, rep) for a in m.attendees)
        ),
        NO_MEETING,
    )
