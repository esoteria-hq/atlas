"""Recover morning routine occurrences and publish completed brief documents without a Device."""

import asyncio
import json
import logging
import sqlite3
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from functools import partial

import httpx

from atlas import config
from atlas.api import calendar, meeting_notes, stuck_connections
from atlas.api.background_loops import passed
from atlas.api.brief_execution import admit, ensure, reject
from atlas.api.contracts.meetings import CalendarListParams, Meeting
from atlas.api.wake_queue import IDLE_HEARTBEAT_EVERY, WakeSnapshot, for_database
from atlas.api.write_up_parts import WriteUpReader
from atlas.connections.reach import Reach, Using
from atlas.harness.agent import Agent, Clock
from atlas.integrations.errors import (
    TRANSIENT_NETWORK_ERRORS,
    ProviderError,
    brief_network_error,
)
from atlas.integrations.providers import Providers
from atlas.skills import first_scan
from atlas.store import (
    brief_notes,
    briefs,
    meetings,
    notifications,
    routines,
    tasks,
    watched_stuck_cards,
)
from atlas.store.connections import Connection
from atlas.store.db import transaction
from atlas.store.rolodex_people import outside, rep_addresses
from atlas.time_zones import time_of_day

logger = logging.getLogger(__name__)

# How long after its slot a morning brief may still start.
MORNING_WINDOW = 7200
# How close to its meeting a pre-meeting brief the queue keeps out is retried before it is stuck.
LAST_CALL = 300
# How long before its meeting the one pre-meeting brief is written (at once for a meeting accepted
# later), by the user's lead. The day before is only a first meeting's (`FIRST_AHEAD`); a daily
# meeting briefed a day ahead would be briefed before the one ahead of it had happened.
AHEAD: dict[config.BriefLead, int] = {
    "15_minutes": 900,
    "30_minutes": 1800,
    "60_minutes": 3600,
    "day_before": 3600,
}
# How long before a first meeting with someone from outside the user's company its one brief is
# written when the user's lead is the day before; a meeting that met before keeps `AHEAD`.
FIRST_AHEAD = 86400
# Seconds between the delivery loop's passes.
PASS_EVERY = 0.5
_DEFAULT_PASS_EVERY = PASS_EVERY
# How often the calendar is read while pre-meeting briefs are on.
CALENDAR_EVERY = 30
# How often it is read while they are off and only a write-up from notes needs it: those notes
# come minutes after a call, so a meeting found a few minutes late loses nothing.
NOTES_CALENDAR_EVERY = 300
# How long after a meeting ends its write-up may still start from the user's notes: Granola
# writes them within minutes of the call, and a write-up hours later is no longer the day's.
NOTES_WINDOW = 7200
# When, in seconds after a meeting ended, its Meeting-notes app is asked for its notes: often at
# first, when they come, then sparser; the last a little inside `NOTES_WINDOW`, so a pass lands.
NOTES_LOOKS = tuple(60 * minutes for minutes in (1, 3, 5, 10, 15, 30, 60, 90, 115))
# Cooldown before opening another "no calendar connected" card after one was recently settled,
# so reconnect/disconnect flaps do not spam duplicate cards.
CALENDAR_REOPEN_COOLDOWN = 3600.0
_CALENDAR = "calendar"
_FROM_NOTES = "notes:"


async def recover(
    agent: Agent,
    database: sqlite3.Connection,
    clock: Clock,
    providers: Providers,
    write_ups: WriteUpReader | None = None,
) -> None:
    """Deliver automatic briefs until cancelled: the morning slot, pre-meeting editions, and
    write-ups from ready transcripts and from the user's Meeting-notes app. An unexpected error
    skips only the part it broke; each new failure is logged once."""
    using = Using(database, providers, clock)
    meetings_now = _Meetings()
    from_notes = _Notes()
    failures: dict[str, str] = {}

    def each(part: str, step: Callable[[], object]) -> None:
        try:
            step()
            failures.pop(part, None)
        except Exception as error:
            if failures.get(part) != repr(error):
                logger.exception("delivering briefs failed (%s); trying again", part)
            failures[part] = repr(error)

    await first_scan.done()
    while True:
        wake = for_database(database)
        snap = wake.snapshot() if wake is not None else (0, 0)
        now = clock()
        each("slots", partial(ensure, database, now.timestamp()))
        each("morning", partial(morning, agent, database, now))
        try:
            await meetings_now.read(
                agent, database, using, now, partial(from_notes.wanted, database)
            )
            failures.pop("calendar", None)
        except Exception as error:
            if failures.get("calendar") != repr(error):
                logger.exception("delivering briefs failed (calendar); trying again")
            failures["calendar"] = repr(error)
        each("pre", partial(premeetings, agent, database, meetings_now.current, now))
        each("post", partial(postmeetings, agent, database, now))
        try:
            await from_notes.read(agent, database, using, now, meetings_now.current)
            failures.pop("notes", None)
        except Exception as error:
            if failures.get("notes") != repr(error):
                logger.exception("delivering briefs failed (notes); trying again")
            failures["notes"] = repr(error)
        each("publish", partial(briefs.publish, database))
        each("stuck", partial(briefs.stick_failed, database, now.timestamp()))
        if write_ups:
            each("write-ups", write_ups.wake)
        passed()
        await _pause_after_pass(database, clock, meetings_now, snap, has_failures=bool(failures))


async def _pause_after_pass(
    database: sqlite3.Connection,
    clock: Clock,
    meetings_now: "_Meetings",
    snap: WakeSnapshot,
    *,
    has_failures: bool,
) -> None:
    wake = for_database(database)
    if wake is not None and PASS_EVERY >= _DEFAULT_PASS_EVERY and not has_failures:
        await wake.pace(snap, seconds=meetings_now.next_wait(clock().timestamp()), on_tick=passed)
        return
    await asyncio.sleep(PASS_EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes


class _Meetings:
    def __init__(self) -> None:
        self.current: list[Meeting] = []
        self._next_poll = 0.0
        self._seen: tuple[str | None, bool] = (None, False)

    def next_wait(self, now: float) -> float:
        candidates: list[float] = [IDLE_HEARTBEAT_EVERY]
        if self._next_poll > now:
            candidates.append(self._next_poll - now)
        if self.current:
            candidates.append(CALENDAR_EVERY)
        return max(PASS_EVERY, min(candidates))

    async def read(
        self,
        agent: Agent,
        database: sqlite3.Connection,
        using: Using,
        now: datetime,
        notes_wanted: Callable[[], bool],
    ) -> None:
        pre = routines.find(database, "brief:pre")
        enabled = bool(pre and pre.enabled and not pre.deleted)
        selected = calendar.selected(using, None)
        calendar_stuck(agent, database, selected, enabled, now)
        seen = (selected.connection.id if selected else None, enabled)
        if seen != self._seen:
            self.current = []
            self._next_poll = 0.0
        self._seen = seen
        if now.timestamp() < self._next_poll:
            return
        notes = notes_wanted()
        self._next_poll = now.timestamp() + (
            CALENDAR_EVERY if enabled or not notes else NOTES_CALENDAR_EVERY
        )
        if not enabled and not notes:
            self.current = []
            return
        window_end = now + timedelta(days=2)
        start = now - timedelta(seconds=NOTES_WINDOW) if notes else now
        result = await calendar.listing(
            using, CalendarListParams(start=start, end=window_end), include_retained=False
        )
        if result.calendar_problem is not None:
            self.current = []
            calendar_stuck(agent, database, calendar.selected(using, None), enabled, now)
            return
        self.current = result.meetings
        if selected and result.calendar == "connected" and not result.incomplete:
            invalidate(agent, database, self.current, selected.connection, now, window_end)


def invalidate(
    agent: Agent,
    database: sqlite3.Connection,
    current: list[Meeting],
    selected: Connection,
    now: datetime,
    end: datetime,
) -> None:
    """Mark stale each pre-meeting brief whose meeting the selected calendar's complete listing
    `current` shows declined, all-day or moved, or leaves out. A meeting of the same account outside
    the listing's window keeps its brief."""
    seen = {m.id: m for m in current}
    account = meetings.calendar_account(selected)
    for identity, meeting_id, starts_at, task_id in database.execute(
        "SELECT id,meeting_id,starts_at,task_id FROM briefs WHERE kind='pre' AND stale=0"
    ).fetchall():
        old = meetings.meeting(database, meeting_id)
        found = seen.get(meeting_id)
        changed = found and (
            found.declined or found.all_day or found.start.isoformat() != starts_at
        )
        missing = (
            not found
            and old
            and (
                _elsewhere(database, meeting_id, old, selected.id, account)
                or now <= datetime.fromisoformat(starts_at) < end
            )
        )
        if changed or missing:
            with transaction(database):
                database.execute("UPDATE briefs SET stale=1 WHERE id=?", (identity,))
                task = tasks.find(database, task_id)
                if task and not tasks.terminal(task):
                    tasks.stop(database, task_id, now=now.timestamp())
                    agent.stop_descendants(task_id)
                notifications.settle(database, [task_id])


def _elsewhere(
    database: sqlite3.Connection,
    meeting_id: str,
    old: dict[str, object],
    connection_id: str,
    account: str,
) -> bool:
    named = meetings.account_of(database, meeting_id)
    return named != account if named else old.get("connection_id") != connection_id


def premeetings(
    agent: Agent, database: sqlite3.Connection, current: list[Meeting], now: datetime
) -> None:
    routine = routines.find(database, "brief:pre")
    if routine is None or not routine.enabled or routine.deleted:
        return
    lead = config.brief_pre_lead()
    for meeting in current:
        remaining = (meeting.start - now).total_seconds()
        if not 0 < remaining <= FIRST_AHEAD:
            continue
        due = pre_brief_at(database, meeting, lead)
        if due is None or now < due:
            continue
        revision = database.execute(
            ("SELECT COUNT(*) FROM briefs WHERE kind='pre' AND meeting_id=? AND stale=1"),
            (meeting.id,),
        ).fetchone()[0]
        occurrence = (
            meeting.id + ":" + meeting.start.isoformat() + ":before-meeting:" + str(revision)
        )
        try:
            admit(
                agent,
                database,
                "pre",
                now,
                meeting_id=meeting.id,
                occurrence=occurrence,
                automatic=True,
                edition="before-meeting",
                stuck=_crowded_out(meeting)
                if remaining <= LAST_CALL and _crowded(database)
                else None,
            )
        except (ValueError, OSError) as error:
            if "queue is full" not in str(error):
                reject(agent, database, "pre", now, occurrence, str(error), meeting.id)


def pre_brief_at(
    database: sqlite3.Connection, meeting: Meeting, lead: config.BriefLead
) -> datetime | None:
    """When the one pre-meeting brief of `meeting` is written at the user's `lead`, as the brief
    loop writes it and Routines' Coming up shows it (`routine_upcoming`); None for a meeting that
    gets none: one not accepted, all-day, left out by the user's switch, or already briefed."""
    if not meeting.accepted or meeting.all_day:
        return None
    if brief_notes.leaves_out(database, "pre", meeting.attendees):
        return None
    if briefs.newest_pre(database, meeting.id):
        return None
    first = lead == "day_before" and _first_outside(database, meeting)
    return meeting.start - timedelta(seconds=FIRST_AHEAD if first else AHEAD[lead])


def _first_outside(database: sqlite3.Connection, meeting: Meeting) -> bool:
    own = rep_addresses(database)
    if not any(outside(address, own) for address in meeting.attendees):
        return False
    snapshot = meetings.meeting(database, meeting.id)
    return snapshot is not None and briefs.last_given(database, snapshot) is None


def _crowded(database: sqlite3.Connection) -> bool:
    return tasks.queued_count(database) >= config.execution_policy().queued_tasks


def _crowded_out(meeting: Meeting) -> str:
    return (
        f"Atlas couldn't start your brief for {meeting.title} before it began: too much other"
        " work was waiting. Try again writes it now."
    )


def morning(agent: Agent, database: sqlite3.Connection, now: datetime) -> None:
    zone = config.rep_timezone()
    routine = routines.find(database, "brief:morning")
    if zone is None or routine is None or not routine.enabled or routine.deleted:
        return
    local = now.astimezone(zone)
    slot = morning_slot(local.date(), zone)
    key, since = "day:" + local.date().isoformat(), (now - slot).total_seconds()
    if since < 0:
        briefs.await_slot(database, key, slot.isoformat())
        return
    next_day = local.date() + timedelta(days=1)
    next_slot = morning_slot(next_day, zone)
    if since > MORNING_WINDOW:
        if briefs.missed(database, key, slot.isoformat()):
            _missed_morning(agent, database, now, key, slot)
        briefs.await_slot(database, "day:" + next_day.isoformat(), next_slot.isoformat())
        return
    try:
        admit(agent, database, "morning", now, automatic=True, occurrence=key, edition="morning")
    except (ValueError, OSError) as error:
        if "queue is full" not in str(error):
            reject(agent, database, "morning", now, key, str(error))
        else:
            briefs.await_slot(database, key, slot.isoformat())
            return
    briefs.await_slot(database, "day:" + next_day.isoformat(), next_slot.isoformat())


def morning_slot(day: date, zone: tzinfo) -> datetime:
    """When the morning brief of the user's `day` is due: every day, weekends too, at their
    morning time in `zone`."""
    return datetime.combine(day, time.fromisoformat(config.brief_morning_time()), zone)


def _missed_morning(
    agent: Agent, database: sqlite3.Connection, now: datetime, key: str, slot: datetime
) -> None:
    why = (
        "too much other work was waiting"
        if tasks.queued_count(database) >= config.execution_policy().queued_tasks
        else "Atlas wasn't running then"
    )
    end = slot + timedelta(seconds=MORNING_WINDOW)
    reason = (
        f"Atlas couldn't start your morning brief between {time_of_day(slot)} and "
        f"{time_of_day(end)}: {why}. Try again writes it now."
    )
    try:
        admit(
            agent,
            database,
            "morning",
            now,
            automatic=True,
            occurrence=key,
            edition="morning",
            stuck=reason,
        )
    except (ValueError, OSError) as error:
        reject(agent, database, "morning", now, key, str(error))


def calendar_stuck(
    agent: Agent,
    database: sqlite3.Connection,
    selected: Reach | None,
    needed: bool,
    now: datetime,
) -> None:
    """Pre-meeting briefs read the calendar: one Atlas lost access to is that connection's Stuck
    card, and none left after one was connected is one Stuck card until a calendar is back."""
    ts = now.timestamp()
    if needed and selected and selected.connection.state == "needs_reconnect":
        watched_stuck_cards.settle(database, _CALENDAR, ts)
        stuck_connections.lost(agent, database, selected.connection, ts)
        return
    if not needed or selected is not None or not meetings.from_a_calendar(database):
        watched_stuck_cards.settle(database, _CALENDAR, ts)
        return
    if watched_stuck_cards.open_task(database, _CALENDAR) is None:
        last_settled = watched_stuck_cards.last_settled_at(database, _CALENDAR)
        if last_settled is not None and 0.0 <= ts - last_settled < CALENDAR_REOPEN_COOLDOWN:
            return
    stuck_connections.ensure_card(
        agent,
        database,
        _CALENDAR,
        title="Meeting briefs need your calendar",
        text=(
            "Atlas writes a brief before each meeting from your calendar, and no calendar is "
            "connected any more. Connect your calendar and Atlas prepares your meetings again."
        ),
        origin_id=_CALENDAR,
        fix="connect",
        connector=calendar_provider(database),
        now=ts,
    )


def calendar_provider(database: sqlite3.Connection) -> str:
    """Where the user's calendar was: the provider of the account their newest calendar meeting
    came from, its connection removed or not, else Google's."""
    for account, provider in database.execute(
        "SELECT m.account, c.provider FROM meetings m LEFT JOIN connections c"
        " ON c.id=m.connection_id WHERE m.account IS NOT NULL OR c.id IS NOT NULL"
        " ORDER BY m.rowid DESC"
    ):
        named = meetings.provider_of(account) if account else provider
        if named in ("google", "microsoft"):
            return str(named)
    return "google"


def postmeetings(agent: Agent, database: sqlite3.Connection, now: datetime) -> None:
    routine = routines.find(database, "brief:post")
    if routine is None or not routine.enabled or routine.deleted:
        with transaction(database):
            database.execute("UPDATE brief_transcript_events SET handled=1 WHERE handled=0")
        return
    for identity, payload in database.execute(
        "SELECT id,payload FROM brief_transcript_events WHERE handled=0 ORDER BY rowid LIMIT 16"
    ).fetchall():
        record = json.loads(payload)
        met = meetings.meeting(database, record["meeting_id"])
        if (
            (met and brief_notes.leaves_out(database, "post", met.get("attendees") or []))
            or briefs.occurrence(database, "post", _FROM_NOTES + record["meeting_id"]) is not None
            or meetings.stray(database, record)
        ):
            with transaction(database):
                database.execute(
                    "UPDATE brief_transcript_events SET handled=1 WHERE id=?", (identity,)
                )
            continue
        try:
            with transaction(database):
                admit(
                    agent,
                    database,
                    "post",
                    now,
                    meeting_id=record["meeting_id"],
                    occurrence=identity,
                    automatic=True,
                    edition="transcript-ready",
                    recording=record,
                )
                database.execute(
                    "UPDATE brief_transcript_events SET handled=1 WHERE id=?", (identity,)
                )
        except (ValueError, OSError) as error:
            if "queue is full" not in str(error):
                with transaction(database):
                    reject(agent, database, "post", now, identity, str(error), record["meeting_id"])
                    database.execute(
                        "UPDATE brief_transcript_events SET handled=1 WHERE id=?", (identity,)
                    )


class _Notes:
    def __init__(self) -> None:
        self._next_pass = 0.0
        self._looked: dict[str, float] = {}

    def wanted(self, database: sqlite3.Connection) -> bool:
        return _post_on(database) and bool(meeting_notes.connected(database))

    async def read(
        self,
        agent: Agent,
        database: sqlite3.Connection,
        using: Using,
        now: datetime,
        calendar_now: list[Meeting],
    ) -> None:
        if now.timestamp() < self._next_pass:
            return
        self._next_pass = now.timestamp() + CALENDAR_EVERY
        waiting = [m for m in calendar_now if _awaits_notes(database, m, now)]
        self._looked = {m.id: self._looked[m.id] for m in waiting if m.id in self._looked}
        due = [m for m in waiting if self._due(m, now)]
        apps = meeting_notes.connected(database) if due and _post_on(database) else []
        if not apps:
            return
        own, zone = rep_addresses(database), config.rep_timezone()
        first = min(m.start for m in due).astimezone(UTC).date()
        last = now.astimezone(UTC).date() + timedelta(days=1)
        all_answered = True
        for app in apps:
            try:
                answer = await meeting_notes.listed(
                    database, using.providers, app, now.timestamp(), first, last
                )
            except (
                *TRANSIENT_NETWORK_ERRORS,
                ProviderError,
                httpx.HTTPError,
                OSError,
                ValueError,
            ) as error:
                all_answered = False
                logger.warning(
                    "couldn't check %s for meeting notes (%s); trying again later",
                    app.name,
                    brief_network_error(error),
                )
                continue
            entries = meeting_notes.entries(answer)
            logger.info("%s lists %d meetings; %d wait on notes", app.name, len(entries), len(due))
            for meeting in list(due):
                found = meeting_notes.find(entries, meeting, calendar_now, own, zone)
                if found == "unsure":
                    logger.warning(
                        "%s's notes of %s can't be told from another meeting of that title;"
                        " Atlas writes it up from them only when the user asks",
                        app.name,
                        meeting.id,
                    )
                if found == "notes":
                    due.remove(meeting)
                    _write_up_from_notes(agent, database, meeting, app, now)
        if all_answered:
            for meeting in due:
                self._looked[meeting.id] = (now - meeting.end).total_seconds()

    def _due(self, meeting: Meeting, now: datetime) -> bool:
        ended = (now - meeting.end).total_seconds()
        last = self._looked.get(meeting.id, -1.0)
        return any(last < look <= ended for look in NOTES_LOOKS)


def _post_on(database: sqlite3.Connection) -> bool:
    routine = routines.find(database, "brief:post")
    return routine is not None and routine.enabled and not routine.deleted


def _awaits_notes(database: sqlite3.Connection, meeting: Meeting, now: datetime) -> bool:
    ended = (now - meeting.end).total_seconds()
    if meeting.all_day or meeting.declined or not 0 <= ended <= NOTES_WINDOW:
        return False
    own = rep_addresses(database)
    return (
        any(outside(a, own) for a in meeting.attendees)
        and not brief_notes.leaves_out(database, "post", meeting.attendees)
        and meetings.latest_recording(database, meeting.id) is None
        and briefs.occurrence(database, "post", _FROM_NOTES + meeting.id) is None
    )


def _write_up_from_notes(
    agent: Agent,
    database: sqlite3.Connection,
    meeting: Meeting,
    app: meeting_notes.NotesApp,
    now: datetime,
) -> None:
    occurrence = _FROM_NOTES + meeting.id
    try:
        admit(
            agent,
            database,
            "post",
            now,
            meeting_id=meeting.id,
            occurrence=occurrence,
            automatic=True,
            edition="notes-ready",
            notes=app,
        )
    except (ValueError, OSError) as error:
        if "queue is full" not in str(error):
            reject(agent, database, "post", now, occurrence, str(error), meeting.id)
