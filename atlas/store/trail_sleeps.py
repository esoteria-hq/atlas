"""Each sleep of the computer Atlas runs on as a Trail record: how long it slept and where Atlas's
catch-up stands, read from the work each time (`computer_sleeps.catch_up`), so the record says
"Catching up" while anything is still to happen and names what didn't finish. No network and no
model."""

import sqlite3
import sys
from collections.abc import Iterable
from datetime import datetime, tzinfo
from itertools import groupby

from atlas.store import computer_sleeps
from atlas.store.computer_sleeps import (
    CatchUp,
    ReadState,
    RoundCatchUp,
    RoutineCatchUp,
    SourceCatchUp,
    WorkState,
)
from atlas.store.trail import By, Entry

_STATES: dict[WorkState, str] = {
    "going": "going",
    "waiting_on_you": "waiting for you",
    "waiting": "waiting",
    "done": "done",
    "failed": "didn't finish",
    "stopped": "stopped",
    "deleted": "deleted",
    "skipped": "skipped",
    "not_started": "not started yet",
}
# The scheduler's and the Round's reasons for passing a run by, in the record's words.
_REASONS = {
    "The occurrence is outside its catch-up window.": "too late to run",
    "The previous occurrence is still active.": "its last run is still going",
    "The task queue is full.": "too much other work",
    "The routine is stuck.": "it is stuck",
}
_PROVIDERS = {"google": "Google", "microsoft": "Microsoft", "slack": "Slack", "linear": "Linear"}


def records(database: sqlite3.Connection, zone: tzinfo) -> list[Entry]:
    """One record per sleep, at the moment Atlas saw the computer wake."""
    return [_entry(each, zone) for each in computer_sleeps.catch_ups(database)]


def _entry(catch_up: CatchUp, zone: tzinfo) -> Entry:
    slept = f"your {_computer()} slept {duration(catch_up.slept_seconds)}"
    if catch_up.pending:
        text = f"Catching up after {slept}"
    elif catch_up.fell_short:
        text = f"Couldn't finish catching up after {slept}"
    elif catch_up.passed_by:
        text = f"Caught up after {slept}, but some of it was skipped"
    else:
        text = f"Caught up after {slept}"
    parts = [
        _when(catch_up, zone),
        _routines(catch_up.routines),
        _round(catch_up.round, catch_up.rounds_missed, zone),
        _sources(catch_up.sources),
    ]
    return Entry(
        id=f"sleep:{catch_up.id}",
        kind="did",
        at=catch_up.woke_at,
        text=text,
        detail=" · ".join(part for part in parts if part),
        origin="atlas:wake",
        by=By("own"),
    )


def duration(seconds: float) -> str:
    """ "45 min", "2 h 10 min", "3 days 4 h"."""
    minutes = int(seconds // 60)
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    if days:
        return f"{days} day{'s' if days > 1 else ''}" + (f" {hours} h" if hours else "")
    if hours:
        return f"{hours} h" + (f" {minutes} min" if minutes else "")
    return f"{minutes} min" if minutes else "under a minute"


def _when(catch_up: CatchUp, zone: tzinfo) -> str:
    """When it slept, in the user's time. Atlas sees a wake on its next pass, so the times are
    about right; a sleep found as Atlas started fell somewhere in Atlas's stop."""
    if catch_up.noticed == "starting":
        return "Found as Atlas started, so when it slept isn't known"
    began = datetime.fromtimestamp(catch_up.woke_at - catch_up.slept_seconds, zone)
    woke = datetime.fromtimestamp(catch_up.woke_at, zone)
    if began.date() == woke.date():
        return f"Asleep from about {_clock(began)} to {_clock(woke)} on {_day(woke)}"
    return f"Asleep from about {_clock(began)} on {_day(began)} to {_clock(woke)} on {_day(woke)}"


def _clock(at: datetime) -> str:
    return f"{at.hour % 12 or 12}:{at:%M} {'am' if at.hour < 12 else 'pm'}"


def _day(at: datetime) -> str:
    return f"{at:%a} {at.day} {at:%b}"


def _computer() -> str:
    return "Mac" if sys.platform == "darwin" else "computer"


def _routines(routines: Iterable[RoutineCatchUp]) -> str:
    said = [_routine(each) for each in routines]
    return ("Routines due: " + "; ".join(said)) if said else "No routine fell due"


def _routine(routine: RoutineCatchUp) -> str:
    state = _STATES[routine.state]
    if routine.reason:
        state += f" ({_REASONS.get(routine.reason, routine.reason)})"
    count = (
        f"{routine.slots} or more"
        if routine.slots == computer_sleeps.MAX_COUNTED_SLOTS
        else str(routine.slots)
    )
    taken = f", 1 of {count} runs due" if routine.slots > 1 else ""
    return f"{routine.name} {state}{taken}"


def _round(slot: RoundCatchUp | None, missed: int, zone: tzinfo) -> str:
    said: list[str] = []
    if missed:
        said.append(f"{missed} Round{'s' if missed > 1 else ''} missed while asleep")
    if slot is not None:
        clock = _clock(datetime.fromtimestamp(slot.slot_at, zone))
        state = _STATES[slot.state] + (f" ({slot.reason})" if slot.reason else "")
        said.append(f"{clock} Round {state}")
    return ", ".join(said)


def _sources(sources: tuple[SourceCatchUp, ...]) -> str:
    """By connection, not by reader: Slack reads each channel on its own."""
    if not sources:
        return "No connection to read"
    states: list[ReadState] = [
        _connection_state({each.state for each in readers})
        for _, readers in groupby(sources, key=lambda each: each.connection_id)
    ]
    reading = [each for each in states if each not in ("removed", "disconnected")]
    if reading:
        said = [f"Connections read {reading.count('read')} of {len(reading)}"]
    else:
        said = ["No connection still to read"]
    failing = {
        f"{_PROVIDERS.get(each.provider, each.provider)} {each.address}"
        + (f": {each.problem}" if each.problem else "")
        for each in sources
        if each.state == "failing"
    }
    said += [f"couldn't read {each}" for each in sorted(failing)]
    gone: tuple[tuple[ReadState, str], ...] = (
        ("disconnected", "disconnected"),
        ("removed", "no longer read"),
    )
    for state, words in gone:
        if count := states.count(state):
            said.append(f"{count} {words} since")
    return ", ".join(said)


def _connection_state(readers: set[ReadState]) -> ReadState:
    """A connection is failing if any reader is, still reading if any is, removed once none of
    its readers is read any longer, and read otherwise."""
    worst: tuple[ReadState, ...] = ("disconnected", "failing", "reading")
    for state in worst:
        if state in readers:
            return state
    return "removed" if readers == {"removed"} else "read"
