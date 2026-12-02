"""What a store declares for Forget everything: a step and the phase it runs in, or
the sessions it holds, which go as the user's Delete takes them; what a step is handed; and the
one thing a step can't do in the store, stop work that is running (`Stopping`, the Agent's port);
and the fate a table can have. `forget_everything` runs the declarations; `forget_everything_tables`
gives each table its fate."""

from __future__ import annotations

import datetime
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import IntEnum
from typing import Protocol


class Phase(IntEnum):
    """When a step runs: each phase's steps after every step of the phase before, and within a
    phase in the order `forget_everything.DECLARED` lists them."""

    BEFORE_THE_SESSIONS = 1
    """What would keep a session's task from going while it stayed."""
    THE_SESSIONS = 2
    """The runner's own: every session a store names goes, as the user's Delete takes it."""
    AFTER_THE_SESSIONS = 3
    """The words the sessions' going leaves."""
    LAST_OF_THE_WORDS = 4
    """A card's worth research, so research that starts again meanwhile reads only what is left."""
    AFTER_EVERY_RUN = 5
    """Traces, once no run that read what went is left to write one, and the memory upkeep's
    progress."""


class Stopping(Protocol):
    """What only the Agent can do for Forget everything: stop work that is running."""

    async def forget_session(self, session_id: str) -> None:
        """Delete the session as the user's Delete does, its running work stopped first; nothing
        when it is already gone."""
        ...

    async def delete_routine(self, routine_id: str) -> None:
        """Delete the routine as `routine.delete` does, its runs stopped."""
        ...


@dataclass
class Forgetting:
    """What every step is handed."""

    database: sqlite3.Connection
    stopping: Stopping
    now: float
    today: datetime.date
    """The user's today, which a page the Rolodex carries over is dated."""
    profile: str
    """The profile's name, which a job's Trace is named by in Langfuse."""
    kept_left_out: int = 0
    """How many Left out people the Rolodex kept by their handles alone; its step sets it."""


@dataclass(frozen=True)
class Step:
    """What one store forgets, in its phase. `run` may be a coroutine function."""

    name: str
    phase: Phase
    run: Callable[[Forgetting], Awaitable[None] | None]


@dataclass(frozen=True)
class Sessions:
    """Sessions a store holds that Forget everything deletes, read when the sessions' phase
    begins. `the_users` counts them in its answer: the user's own sessions."""

    name: str
    of: Callable[[sqlite3.Connection], list[str]]
    the_users: bool = False


type Declaration = Step | Sessions


# The name a fate gives the runner's own phase, where every session a store names goes.
THE_SESSIONS = "the sessions"


@dataclass(frozen=True)
class Forgotten:
    """Every row goes, by the step named (`by`), or by a cascade from the rows it takes."""

    by: str


@dataclass(frozen=True)
class Thinned:
    """The step named takes some rows; `keeps` says which stay and why."""

    by: str
    keeps: str


@dataclass(frozen=True)
class Scrubbed:
    """The rows stay and the step named takes their words; `keeps` says what stays and why."""

    by: str
    keeps: str


@dataclass(frozen=True)
class GoesWith:
    """Each row goes with the row of `parent` it hangs from (by a cascading foreign key, or a
    trigger on its delete): with a session Forget everything deletes, or a forgotten observation.
    One whose parent stays stays with it."""

    parent: str


@dataclass(frozen=True)
class Kept:
    """The rows stay, words and all; `why` says why."""

    why: str


@dataclass(frozen=True)
class NoWords:
    """The rows stay: they hold none of the user's words or anyone's (`why`: what they hold)."""

    why: str


type Fate = Forgotten | Thinned | Scrubbed | GoesWith | Kept | NoWords
