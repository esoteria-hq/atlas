"""Start Atlas's rounds through the user's own day (`proactivity.rounds`).

See docs/adr/2026-11-09-the-users-word-on-writing-first-is-a-setting.md."""

import logging
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from atlas import config
from atlas.api.brief_delivery import MORNING_WINDOW
from atlas.config_proactivity import RoundSettings
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent
from atlas.proactive import round_messages
from atlas.store import briefs, coordinator_reports, emergency_stop, rounds, routines, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

_BRIEF_CHARS = 6000
logger = logging.getLogger(__name__)


class Rounds:
    """The round tick, a step of each pass (`api.own_work`), remembering between its passes the
    slot it has nothing left to do in (its round done), so later passes in that slot read only the
    clock and config.yaml."""

    def __init__(self, agent: Agent, database: sqlite3.Connection, devices: Devices | None):
        self._agent, self._database, self._devices = agent, database, devices
        self._settled: str | None = None
        self._started = False
        self._warned_no_timezone = False

    def tick(self, now: float) -> None:
        """Start the slot's round when it is due; a full queue leaves it for a later pass. A slot
        passed by says why; the first pass after a start marks the day's slots that passed while
        Atlas wasn't running as missed."""
        if emergency_stop.is_active(self._database):
            return
        settings = config.proactivity_settings()
        zone = config.rep_timezone()
        if zone is None:
            if not self._warned_no_timezone:
                self._warned_no_timezone = True
                logger.warning(
                    "Rounds paused: no user timezone is configured yet (rep_timezone is unset)."
                )
            return
        self._warned_no_timezone = False
        local = datetime.fromtimestamp(now, zone)
        slot = _slot(settings.rounds, local)
        if slot is None:
            return
        moment = slot.astimezone(UTC).isoformat()
        if not self._started:
            self._started = True
            _missed(self._database, settings.rounds, slot, now)
        if not settings.enabled:
            _skipped(self._database, slot, "proactivity is off", now)
            return
        if moment == self._settled:
            return
        agent, database = self._agent, self._database
        done = _round(agent, database, self._devices, settings.rounds, slot, now)
        if done:
            self._settled = moment


def _round(
    agent: Agent,
    database: sqlite3.Connection,
    devices: Devices | None,
    settings: RoundSettings,
    slot: datetime,
    now: float,
) -> bool:
    occurrence = "round:" + slot.astimezone(UTC).isoformat()
    if rounds.done(database, occurrence):
        return True
    if rounds.at_work(database):
        _skipped(database, slot, "the last Round is still at work", now)
        return False
    if coordinator_reports.working(database):
        return False
    if not round_messages.has_anything(database):
        _skipped(database, slot, "nothing for the round to go over", now)
        return True
    first = not rounds.since(database, _day(slot).timestamp())
    brief = _todays_brief(database, slot) if first else None
    if first and not _morning_settled(brief, now):
        _skipped(database, slot, "the day's first Round waits for the morning brief", now)
        return False
    with transaction(database):
        if tasks.queued_count(database) >= config.execution_policy().queued_tasks:
            _skipped(database, slot, "the task queue is full", now)
            return False
        opening = round_messages.opening(
            database,
            devices,
            slot.timestamp(),
            now=now,
            morning=_morning(brief),
            closes_day=_last_of_day(settings, slot),
        )
        task = agent.admit(
            uuid.uuid4().hex,
            opening.heading,
            trigger="round",
            toolset="round",
            model_text=opening.text,
            # The round is the Coordinator's hourly job
            # (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md).
            surface="coordinator",
        )
        rounds.record(database, occurrence, slot.timestamp(), task.id, now, opening.apps)
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
        )
    return True


def _skipped(database: sqlite3.Connection, slot: datetime, reason: str, now: float) -> None:
    with transaction(database):
        rounds.skipped(
            database, "round:" + slot.astimezone(UTC).isoformat(), slot.timestamp(), reason, now=now
        )


def _missed(
    database: sqlite3.Connection, settings: RoundSettings, current: datetime, now: float
) -> None:
    every = timedelta(minutes=settings.every_minutes)
    start = _day(current) + timedelta(hours=settings.day_start_hour)
    latest = rounds.latest_slot(database, since=start.timestamp(), until=current.timestamp())
    if latest is None:
        return
    slot = datetime.fromtimestamp(latest, current.tzinfo) + every
    with transaction(database):
        while slot < current:
            occurrence = "round:" + slot.astimezone(UTC).isoformat()
            if not rounds.known(database, occurrence):
                rounds.missed(database, occurrence, slot.timestamp(), now=now)
            slot += every


def _slot(settings: RoundSettings, local: datetime) -> datetime | None:
    start = _day(local) + timedelta(hours=settings.day_start_hour)
    if not start <= local < _end(settings, local):
        return None
    every = timedelta(minutes=settings.every_minutes)
    return start + every * ((local - start) // every)


def _last_of_day(settings: RoundSettings, slot: datetime) -> bool:
    return slot + timedelta(minutes=settings.every_minutes) >= _end(settings, slot)


def _end(settings: RoundSettings, local: datetime) -> datetime:
    return _day(local) + timedelta(hours=settings.day_end_hour)


def _day(local: datetime) -> datetime:
    return local.replace(hour=0, minute=0, second=0, microsecond=0)


@dataclass(frozen=True)
class _Brief:
    # Whether the morning brief is on, and when today's is due.
    on: bool
    due_at: float
    # Today's occurrence's run (None before it was admitted) and its document's body so far.
    found: bool
    task: tasks.Task | None
    body: str


def _todays_brief(database: sqlite3.Connection, slot: datetime) -> _Brief | None:
    zone = config.rep_timezone()
    if zone is None:
        return None
    routine = routines.find(database, "brief:morning")
    day = slot.astimezone(zone).date()
    due = datetime.combine(day, time.fromisoformat(config.brief_morning_time()), zone)
    found = briefs.occurrence(database, "morning", "day:" + day.isoformat())
    document = briefs.get(database, found["id"]) if found else None
    return _Brief(
        on=routine is not None and routine.enabled and not routine.deleted,
        due_at=due.timestamp(),
        found=found is not None,
        task=tasks.find(database, found["task_id"]) if found else None,
        body=str(document["body"] or "") if document else "",
    )


def _morning_settled(brief: _Brief | None, now: float) -> bool:
    if brief is None or not brief.on or now > brief.due_at + MORNING_WINDOW:
        return True
    if not brief.found:
        return False
    task = brief.task
    if task is None or task.status in TASKS.group("stalled"):
        return True
    return task.status == "completed" and (not task.result or bool(brief.body))


def _morning(brief: _Brief | None) -> str | None:
    if brief is None or not brief.body:
        return None
    cut = len(brief.body) > _BRIEF_CHARS
    return (
        "This morning's brief, as the user got it"
        + (" (its start)" if cut else "")
        + ":\n"
        + brief.body[:_BRIEF_CHARS]
    )
