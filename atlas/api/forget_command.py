"""`atlas forget-everything [--next-tester]`: the Forget everything the app's button runs
(`api.forgetting.forget`), run with the profile's engine and worker stopped, through engine parts
built offline as `atlas serve` builds them: the profile's own providers and cloud computer (with
its machine broker), an Agent and the live sessions with nothing running in them, and the
background loops with none started. `profilectl reset` runs it as the profile's user to reset a
test profile. With `next_tester`, Atlas's own past work and every brief and file it made go too
(`store.forget_for_next_tester`)."""

import asyncio
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass

from atlas import config
from atlas.api import forgetting
from atlas.api.background_loops import BackgroundLoops
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent, Clock, utc_now
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_config import cloud_computer_from_config
from atlas.integrations.providers import Providers, providers_from_config
from atlas.store import db, sessions
from atlas.store.event_numbers import StoredEventNumbers


class EngineRunning(RuntimeError):
    """The profile's API or worker has its database open; nothing was forgotten."""


@dataclass(frozen=True)
class Counted:
    """What is left of the user's old world: their chats, the briefs, and every file Atlas made
    that is kept (no PDF copy), whether or not Documents lists it. Documents lists only a file
    that reached the user, within its window, so after a Forget everything without `next_tester`
    the files a gone chat made are counted here but listed nowhere."""

    chats: int
    briefs: int
    files: int

    def __str__(self) -> str:
        return f"{self.chats} chats, {self.briefs} briefs, {self.files} files"


@dataclass(frozen=True)
class Reset:
    before: Counted
    after: Counted


@dataclass(frozen=True)
class _Accounts:
    clock: Clock
    providers: Providers
    cloud_computer: CloudComputer | None


@dataclass(frozen=True)
class _Engine:
    """The engine parts Forget everything stops work through (`forgetting.Engine`), with nothing
    running in them."""

    database: sqlite3.Connection
    agent: Agent
    sessions: LiveSessions
    loops: BackgroundLoops
    your_voice: "_NoLearning"
    accounts: _Accounts


class _NoLearning:
    """Your voice with no learning going, as in a stopped engine."""

    async def aclose(self) -> None:
        return None


async def run(*, next_tester: bool, clock: Clock = utc_now) -> Reset:
    """Forget everything, and with `next_tester` Atlas's own past work and every brief and file it
    made, through the profile's own providers and cloud computer.

    Forget everything's hold (`forgetting.holding`) is taken first and kept to the end; then it
    raises EngineRunning, nothing changed, while the profile's API or worker has its database
    open (`db.leave_wal`). An API or worker started after that check starts no new work through
    the doors that ask the hold (task pickup, a run, a job's claim, Your voice's learning), but
    its background loops would run, since only an engine's own Forget everything pauses them:
    `profilectl reset` keeps the units stopped meanwhile. Raises `forgetting.NotForgotten` when
    another Forget everything holds the profile or it couldn't forget, and
    `forgetting.NotFinished` when the forgotten bytes couldn't come off the disk. Running it again
    ends the same."""
    with forgetting.holding():
        with closing(db.open_database()) as checking:
            if not db.leave_wal(checking):
                raise EngineRunning(
                    "The profile's engine or worker is running: stop them first. Nothing was "
                    "forgotten."
                )
            checking.execute("PRAGMA journal_mode=WAL")
        with closing(db.connect()) as database:
            before = counted(database)
            accounts = _Accounts(clock, providers_from_config(), cloud_computer_from_config())
            try:
                await forgetting.forget_held(_offline(database, accounts), next_tester=next_tester)
            finally:
                if accounts.cloud_computer is not None:
                    await accounts.cloud_computer.aclose()
                await accounts.providers.aclose()
            return Reset(before, counted(database))


def _offline(database: sqlite3.Connection, accounts: _Accounts) -> _Engine:
    loops = BackgroundLoops()
    agent = Agent(
        database,
        None,
        language_model=config.language_model(),
        profile=config.profile_name(),
        clock=accounts.clock,
        providers=accounts.providers,
        cloud_computer=accounts.cloud_computer,
        one_offs=loops.one_offs,
    )
    live = LiveSessions(numbers=StoredEventNumbers(database), clock=accounts.clock)
    return _Engine(database, agent, live, loops, _NoLearning(), accounts)


def counted(database: sqlite3.Connection) -> Counted:
    return Counted(
        len(sessions.the_reps_sessions(database)),
        database.execute("SELECT count(*) FROM briefs").fetchone()[0],
        database.execute("SELECT count(*) FROM published_files WHERE copy_of IS NULL").fetchone()[
            0
        ],
    )


def run_command(*, next_tester: bool) -> None:
    """Prints what was there before and after; exits 1, saying why, when nothing was forgotten or
    it didn't finish."""
    try:
        reset = asyncio.run(run(next_tester=next_tester))
    except (EngineRunning, forgetting.NotForgotten, forgetting.NotFinished) as refused:
        sys.exit(f"atlas forget-everything: {refused}")
    print(f"Forgot everything: {reset.before} before, {reset.after} after.")
