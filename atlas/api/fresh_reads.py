"""One policy for every fresh read: a source family's adapter only reads, returning what it read or
raising what stopped it, and `prepare` decides what the work does next, in one order for every
source (docs/adr/2026-11-05-one-policy-decides-every-fresh-read.md)."""

import asyncio
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from atlas import config
from atlas.api.routine_guard import Environment, ExecutionConnection, stuck
from atlas.authority import AuthorityChanged
from atlas.connections.reach import Using
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.harness.agent import Agent
from atlas.integrations.errors import ProviderError
from atlas.proactive import event_messages
from atlas.store import first_discovery, observations, routine_recovery, source_positions, tasks
from atlas.store.db import transaction

# The read's own time limit when its family names none.
READ_WITHIN_S = 30.0
# What first discovery's run ends with when its read fails: its batch retries itself.
DISCOVERY_RETRIES = "Initial discovery will retry its source."


@dataclass(frozen=True)
class Fresh:
    """What the read found, given to Atlas as the fresh read, and what it left out."""

    context: dict[str, Any]
    left_out: Sequence[str] = ()


class Gone(Exception):
    """What admitted the work no longer holds (`why`, in an Admin's words): the work is fenced."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why


class Settled(Exception):
    """The read shows nothing is left for Atlas to do: the work completes."""


class Unreadable(Exception):
    """The source can't be read until the user restores access: `reason` says why. `sentence`,
    when given, is the stuck card's whole sentence in place of the family's."""

    def __init__(self, reason: str, *, sentence: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.sentence = sentence


class Transient(Unreadable):
    """The source may answer if asked again: the work retries quietly before it shows."""


type Read = Callable[
    [Using, tasks.Task, observations.Observation, Devices | None], Awaitable[Fresh]
]
type Check = Callable[[sqlite3.Connection, observations.Observation], bool]


@dataclass(frozen=True)
class Reader:
    """How one source family is read again. `changed` is the fence's words when what admitted the
    work changed; `unreadable` begins the stuck card's sentence, the reason ending it; `silent` is
    the reason when the source failed without one (a timeout). `bound`, when the family's
    admission rests on an event binding, says it still holds. `within` is the read's time limit.
    `health` is the source-position product whose health the fresh read itself proves, where a
    failed read is recorded (Slack's `slack`); None for sources whose health their collectors
    prove."""

    read: Read
    changed: str
    unreadable: str
    silent: str
    bound: Check | None = None
    within: float = READ_WITHIN_S
    health: str | None = None


# What a source read may raise. Anything else is a fault, and the work fails as any preparation
# that breaks does.
_READ_ERRORS = (
    Gone,
    Settled,
    Unreadable,
    AuthorityChanged,
    ProviderError,
    TimeoutError,
    httpx.HTTPError,
    NotAnswered,
    Refused,
)
_TRANSIENT_KINDS = frozenset({"failed", "rate_limited"})


async def prepare(
    agent: Agent,
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    reader: Reader,
    *,
    current: Check,
    devices: Devices | None = None,
) -> bool:
    """Read the source under `reader`'s time limit, then, whatever the read gave: work the run no
    longer owns is left alone; with proactivity off it is made ready for when it is back on; once
    what admitted it no longer holds (`current`, then `reader.bound`) it is fenced; a fresh read is
    added and True returned; settled work completes; an unreadable source is recorded where its
    health is read, then retried quietly when it may answer again, else its card is stuck. False
    whenever the work does not start now."""
    outcome: Fresh | Settled | Gone | Unreadable
    try:
        async with asyncio.timeout(reader.within):
            outcome = await reader.read(using, task, observation, devices)
    except _READ_ERRORS as error:
        outcome = _outcome(error, reader)
    database, now = using.database, using.clock().timestamp()
    if not tasks.owned(database, task, now=now):
        return False
    if not config.proactivity_settings().enabled:
        tasks.finish(database, task, "ready", now=now)
        return False
    if isinstance(outcome, Gone) or not _admitted(database, observation, reader, current):
        why = outcome.why if isinstance(outcome, Gone) else reader.changed
        tasks.fence(database, task.id, why=why, now=now)
        return False
    if isinstance(outcome, Settled):
        tasks.finish(database, task, "completed", now=now)
        return False
    if isinstance(outcome, Unreadable):
        _unreadable(agent, using, task, observation, reader, outcome)
        return False
    event_messages.add_fresh_read(
        database, task.session_id, observation, outcome.context, now, left_out=outcome.left_out
    )
    return True


def _outcome(error: BaseException, reader: Reader) -> Settled | Gone | Unreadable:
    """A read error as the outcome it is, the same for every source."""
    if isinstance(error, (Settled, Gone, Unreadable)):
        return error
    if isinstance(error, AuthorityChanged):
        return Gone(reader.changed)
    reason = str(error) or reader.silent
    if isinstance(error, ProviderError) and error.kind not in _TRANSIENT_KINDS:
        return Unreadable(reason)
    if isinstance(error, Refused):
        return Unreadable(reason)
    return Transient(reason)


def _admitted(
    database: sqlite3.Connection,
    observation: observations.Observation,
    reader: Reader,
    current: Check,
) -> bool:
    return current(database, observation) and (
        reader.bound is None or reader.bound(database, observation)
    )


def _unreadable(
    agent: Agent,
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    reader: Reader,
    outcome: Unreadable,
) -> None:
    database, now = using.database, using.clock().timestamp()
    if reader.health is not None:
        source_positions.problem(
            database, observation.connection_id, reader.health, outcome.reason, now
        )
    if task.toolset == "first_discovery":
        with transaction(database):
            first_discovery.problem(database, observation.connection_id, outcome.reason, now)
        tasks.fail(database, task.id, DISCOVERY_RETRIES, now=now)
        return
    if isinstance(outcome, Transient) and routine_recovery.defer(
        database, task, outcome.reason, now
    ):
        tasks.finish(database, task, "waiting", now=now, wait_reason="routine-retry")
        return
    stuck(
        ExecutionConnection(database, agent, Environment(using.clock, None)),
        task,
        outcome.sentence or reader.unreadable + outcome.reason,
    )
