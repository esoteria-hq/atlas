"""Verify live meeting context before an authenticated on-demand brief request; asking again for
a meeting whose brief is stuck tries that same brief again. A chat's request first takes the brief
that already stands (`standing`): today's morning brief, a meeting's own, verified on the live
calendar first, so a cancelled meeting's old brief is never handed back. A request while that
brief is still on its way joins it (`going`): Run now pressed again, or pressed while the
scheduled brief is being written, writes no second brief beside it."""

import sqlite3
from dataclasses import dataclass
from typing import Any

import httpx

from atlas import config
from atlas.api import calendar
from atlas.api.brief_execution import admit
from atlas.api.contracts.briefs import BriefKind, BriefParams, BriefRunResult
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations.errors import MeetingCancelled, ProviderError
from atlas.store import briefs, coordinator_reports, meetings, tasks


async def generate(agent: Agent, using: Using, params: BriefParams) -> BriefRunResult:
    """Verify the live invite before admission; refuse unavailable calendars. The brief still on
    its way is the one asked for."""
    meeting_id = params.meeting_id
    if params.kind == "pre":
        meeting_id = await _verified(using, params)
        stuck = briefs.stuck_edition(using.database, "pre", meeting_id)
        if stuck and tasks.continue_task(
            using.database, stuck["task_id"], now=using.clock().timestamp()
        ):
            return BriefRunResult(task_id=stuck["task_id"], document_id=stuck["id"])
    newest = _newest(using, params.kind, meeting_id)
    if newest and newest.on_its_way:
        return newest.run
    return admit(agent, using.database, params.kind, using.clock(), meeting_id=meeting_id)


async def standing(using: Using, params: BriefParams) -> BriefRunResult | None:
    """The brief already standing for what is asked: today's morning brief (the user's day), a
    meeting's newest pre-meeting brief (once its invite is verified live), or the write-up of its
    latest recording, written, on its way, or waiting on the user's answer or yes. None when there
    is none, the last one didn't finish or is stuck, or it was kept quiet (dropped as nothing new,
    so the user never had it), so a new one is written."""
    newest = _newest(using, params.kind, await _asked(using, params))
    if newest is None or coordinator_reports.dropped(using.database, newest.task.id):
        return None
    return newest.run if stands(newest.brief["body"], newest.task) else None


async def going(using: Using, params: BriefParams) -> BriefRunResult | None:
    """The brief asked for while Atlas is still writing it (`briefs.on_its_way`), as `standing`
    finds it; None once it is written or stuck, so a fresh one is written."""
    newest = _newest(using, params.kind, await _asked(using, params))
    return newest.run if newest and newest.on_its_way else None


def stands(body: str, task: tasks.Task) -> bool:
    """Whether a brief stands for a chat to take: written, or being written (`briefs.state`: on
    its way, or waiting on the user's answer or yes, which its card asks them)."""
    return briefs.state(body, task.status, task.wait_reason) in {"ready", "drafting"}


@dataclass(frozen=True)
class _Newest:
    """The newest brief of what is asked, and its task."""

    brief: dict[str, Any]
    task: tasks.Task

    @property
    def on_its_way(self) -> bool:
        return briefs.on_its_way(self.brief["body"], self.task.status, self.task.wait_reason)

    @property
    def run(self) -> BriefRunResult:
        return BriefRunResult(task_id=self.task.id, document_id=self.brief["id"])


async def _asked(using: Using, params: BriefParams) -> str | None:
    """The meeting asked about, a pre-meeting brief's verified on the live calendar first."""
    if params.kind == "pre" and params.meeting_id:
        return await _verified(using, params)
    return params.meeting_id


def _newest(using: Using, kind: BriefKind, meeting_id: str | None) -> _Newest | None:
    """The newest brief of what is asked and its task: today's morning brief, the meeting's
    newest pre-meeting brief, or the write-up of its latest recording."""
    database = using.database
    if kind == "morning":
        zone = config.rep_timezone()
        now = using.clock()
        day = (now.astimezone(zone) if zone else now).date().isoformat()
        row = database.execute(
            "SELECT id FROM briefs WHERE kind='morning' AND for_date=? AND meeting_id IS NULL"
            " AND stale=0 AND refused=0 ORDER BY created_at DESC, rowid DESC LIMIT 1",
            (day,),
        ).fetchone()
        identity = row[0] if row else None
    elif kind == "pre" and meeting_id:
        newest = briefs.newest_pre(database, meeting_id)
        identity = newest[0] if newest else None
    elif kind == "post" and meeting_id:
        identity = _latest_write_up(database, meeting_id)
    else:
        return None
    found = briefs.get(database, identity) if identity else None
    task = tasks.find(database, found["task_id"]) if found else None
    return _Newest(found, task) if found and task else None


async def meeting_of(using: Using, given: str) -> str:
    """Atlas's id of the meeting a chat names, by Atlas's own id or by the event_id
    ListCalendarEvents gives for it: a meeting Atlas keeps on any connected calendar account, the
    selected one first, else one read live on the selected account's primary calendar and kept
    (live 2026-11-09: Google's id was refused though that meeting's brief was written). Which
    account a pre-meeting brief may be for is `_verified`'s. Raises ValueError saying where to
    get an id, or what the calendar said when it couldn't be read."""
    if meetings.meeting(using.database, given):
        return given
    selected = calendar.selected(using, None)
    if selected is None:
        raise ValueError(_NO_CALENDAR)
    connected = [selected, *calendar.accounts(using)]
    known = meetings.of_event(using.database, given, [r.connection.id for r in connected])
    if known:
        return known
    try:
        found = await calendar.of_event(using, selected, given)
    except MeetingCancelled as error:
        raise ValueError(str(error)) from error
    except (ProviderError, httpx.RequestError) as error:
        said = str(error) or "it couldn't be reached."
        raise ValueError(f"Atlas couldn't read {selected.account}'s calendar: {said}") from error
    if found is None:
        raise ValueError(_not_on(selected.account))
    return found.id


_NO_CALENDAR = "Briefs follow a connected calendar; ask the user to connect one with Calendar on."


def _not_on(account: str) -> str:
    """Said as Grok Bot's refusals are, what didn't happen and the next step (live 2026-11-11: a
    refusal read as a setting to change was worked around with a brief written inline, and the
    user was never told none was saved)."""
    return (
        f"No brief was made, and none is saved: briefs follow only {account}'s primary calendar, "
        "and that meeting isn't on it. If the meeting is in another of the user's accounts, tell "
        "the user in your reply that no saved brief could be made for it, even if you prepare "
        "them another way, and that briefs follow that account once they pick it under Calendar "
        f"account on the Calendar page. If it is on {account}'s primary calendar, pass the "
        "event_id ListCalendarEvents gives for it."
    )


async def _verified(using: Using, params: BriefParams) -> str:
    """The meeting a pre-meeting brief is for, its invite checked on the selected calendar now."""
    meeting = meetings.meeting(using.database, params.meeting_id) if params.meeting_id else None
    selected = calendar.selected(using, None)
    if selected is None:
        raise ValueError(_NO_CALENDAR)
    if not meeting or meeting.get("connection_id") != selected.connection.id:
        raise ValueError(_not_on(selected.account))
    if await calendar.refresh(using, str(meeting["id"])) is None:
        raise ValueError(
            "Atlas could not verify this meeting. Check the calendar connection or cancellation."
        )
    return str(meeting["id"])


def _latest_write_up(database: sqlite3.Connection, meeting_id: str) -> str | None:
    """The meeting's newest write-up, when it was written from the meeting's latest recording: a
    meeting recorded again gets the newest recording's write-up, not the old one."""
    row = database.execute(
        "SELECT id, source_recording_id FROM briefs WHERE kind='post' AND meeting_id=?"
        " AND stale=0 AND refused=0 ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (meeting_id,),
    ).fetchone()
    if row is None:
        return None
    latest = meetings.latest_recording(database, meeting_id)
    return None if latest is not None and latest["id"] != row[1] else str(row[0])
