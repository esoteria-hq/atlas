"""Start Atlas's rounds through the rep's own day (`proactivity.rounds`), on the rep's saved time
zone, none before one is saved: one round a slot (its occurrence the slot's moment), only the
current slot after downtime or a sleep, none while the last round is still at work or proactivity
is off,
the day's first round only once that day's morning brief went, ended without one or had its
window pass, and the day's last told it closes the day. A slot that doesn't run says why
(`rounds.skipped`), and slots that passed while Atlas wasn't running, or the computer it runs on
slept, are recorded as missed.
Once a slot's round is done, its later passes read nothing more (`Rounds`). An Open item's Next
check needs no round: it starts its own Wake-up when it comes due (`proactive.next_check_wakes`).
The hours the user lets Atlas write first (`config.writing_first`) stop neither: a round brings
no card, and the notice of a card a check or a Wake-up brings waits for the hours itself
(`store.notifications.claim`;
docs/adr/2026-11-09-the-users-word-on-writing-first-is-a-setting.md)."""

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
from atlas.store import briefs, computer_sleeps, coordinator_reports, rounds, routines, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

# The most of the morning brief the day's first round reads in its message.
_BRIEF_CHARS = 6000


class Rounds:
    """The round tick, a step of each pass (`api.own_work`), remembering between its passes the
    slot it has nothing left to do in (its round done), so later passes in that slot read only the
    clock and config.yaml."""

    def __init__(self, agent: Agent, database: sqlite3.Connection, devices: Devices | None):
        self._agent, self._database, self._devices = agent, database, devices
        self._settled: str | None = None
        self._seen: str | None = None

    def tick(self, now: float) -> None:
        """Start the slot's round when it is due; a full queue leaves it for a later pass. A slot
        passed by says why; the first pass in a slot, after a start or a sleep, marks the day's
        slots that passed with no pass at all as missed."""
        settings = config.proactivity_settings()
        zone = config.rep_timezone()
        if zone is None:
            # The user's day isn't known yet (a new profile before the desktop saved its zone):
            # a slot on any other clock would fall at an hour of someone else's day.
            return
        local = datetime.fromtimestamp(now, zone)
        slot = _slot(settings.rounds, local)
        if slot is None:
            return
        moment = slot.astimezone(UTC).isoformat()
        if moment != self._seen:
            self._seen = moment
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
    """Start the slot's round when it is due, recorded with its task so a slot is done once;
    whether the slot has had its round."""
    occurrence = "round:" + slot.astimezone(UTC).isoformat()
    if rounds.done(database, occurrence):
        return True
    if rounds.at_work(database):
        _skipped(database, slot, "the last Round is still at work", now)
        return False
    if coordinator_reports.working(database):
        # The Coordinator is deciding on reports; its round starts once it is done, this slot.
        _skipped(database, slot, "the Coordinator is deciding on reports", now)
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
    """Today's slots between the last one known (ran, skipped or missed) and `current`: they
    passed while Atlas wasn't running or the computer slept. With none known today (a new
    profile), nothing is."""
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
                at = slot.timestamp()
                asleep = computer_sleeps.asleep_at(database, at)
                reason = rounds.ASLEEP if asleep else rounds.NOT_RUNNING
                rounds.missed(database, occurrence, at, reason, now=now)
            slot += every


def slot_at(now: float) -> float | None:
    """The moment of the Round slot `now` falls in, on the user's clock; None before their time
    zone is known, with proactivity off or outside their day."""
    settings = config.proactivity_settings()
    zone = config.rep_timezone()
    if zone is None or not settings.enabled:
        return None
    slot = _slot(settings.rounds, datetime.fromtimestamp(now, zone))
    return slot.timestamp() if slot else None


def _slot(settings: RoundSettings, local: datetime) -> datetime | None:
    """The round slot `local` falls in, on the rep's wall clock; None outside the rep's day."""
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
    """The day's morning brief as the day's first round waits on it."""

    # Whether the morning brief is on, and when today's is due.
    on: bool
    due_at: float
    # Today's occurrence's run (None before it was admitted) and its document's body so far.
    found: bool
    task: tasks.Task | None
    body: str


def _todays_brief(database: sqlite3.Connection, slot: datetime) -> _Brief | None:
    """The rep's morning brief for the day `slot` falls in, read once a pass; None with no time
    zone saved."""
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
    """Whether the day's morning brief went, or ended without one, or its window passed with it
    still unsettled; true when it is off."""
    if brief is None or not brief.on or now > brief.due_at + MORNING_WINDOW:
        return True
    if not brief.found:
        return False
    task = brief.task
    if task is None or task.status in TASKS.group("stalled"):
        return True
    # A finished brief is settled once delivered, which follows its run's end.
    return task.status == "completed" and (not task.result or bool(brief.body))


def _morning(brief: _Brief | None) -> str | None:
    """The day's morning brief as the user got it, for the day's first round."""
    if brief is None or not brief.body:
        return None
    cut = len(brief.body) > _BRIEF_CHARS
    return (
        "This morning's brief, as the user got it"
        + (" (its start)" if cut else "")
        + ":\n"
        + brief.body[:_BRIEF_CHARS]
    )
