"""Forget everything in the store: every store's declaration (`FORGETTING`), run phase by phase
(`forgetting.Phase`), with the Agent's part asked of a `Stopping`. What each table holds of the
user's words, and what happens to it, is `forget_everything_tables`; the memory files and Your
voice are the API's, before this, and the frozen prompts' rebuild after it; then the forgotten
bytes come off the disk (`off_the_disk`)."""

import asyncio
import datetime
import inspect
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from atlas.store import (
    answered_requests,
    card_dismissals,
    coordinator_reports,
    coordinator_runs,
    day_starters,
    demonstrations,
    desktop_sends,
    financial_forget,
    first_discovery,
    github_events,
    glances,
    heartbeat_file,
    linear_events,
    memory_upkeep,
    messaging_events,
    observations,
    open_item_checks,
    page_asks,
    page_suggestions,
    passed_over,
    reps_words,
    rolodex_forget,
    rolodex_readings,
    rounds,
    routine_memory,
    routine_proposals,
    routines,
    secret_requests,
    sessions,
    suggestion_events,
    takes,
    traces,
    wake_ups,
)
from atlas.store.db import open_database
from atlas.store.forgetting import Declaration, Forgetting, Phase, Sessions, Step, Stopping

# Within a phase, in this order.
DECLARED: tuple[Declaration, ...] = (
    *routine_memory.FORGETTING,
    *sessions.FORGETTING,
    *page_asks.FORGETTING,
    *reps_words.FORGETTING,
    *rolodex_readings.FORGETTING,
    *wake_ups.FORGETTING,
    *coordinator_runs.FORGETTING,
    *rounds.FORGETTING,
    *first_discovery.FORGETTING,
    *routines.FORGETTING,
    *passed_over.FORGETTING,
    *open_item_checks.FORGETTING,
    *heartbeat_file.FORGETTING,
    *desktop_sends.FORGETTING,
    *observations.FORGETTING,
    *glances.FORGETTING,
    *coordinator_reports.FORGETTING,
    *page_suggestions.FORGETTING,
    *day_starters.FORGETTING,
    *suggestion_events.FORGETTING,
    *takes.FORGETTING,
    *secret_requests.FORGETTING,
    *demonstrations.FORGETTING,
    *card_dismissals.FORGETTING,
    *routine_proposals.FORGETTING,
    *linear_events.FORGETTING,
    *github_events.FORGETTING,
    *messaging_events.FORGETTING,
    *rolodex_forget.FORGETTING,
    *financial_forget.FORGETTING,
    *traces.FORGETTING,
    *memory_upkeep.FORGETTING,
    *answered_requests.FORGETTING,
)


@dataclass(frozen=True)
class Forgot:
    sessions: int
    """How many of the user's own sessions went."""
    kept_left_out: int
    """How many Left out people the Rolodex kept by their handles alone."""


async def forget_everything(
    database: sqlite3.Connection,
    stopping: Stopping,
    *,
    now: float,
    today: datetime.date,
    profile: str,
    also: tuple[Declaration, ...] = (),
) -> Forgot:
    """Run every declared step, and those `also` declares after the stores' own in each phase,
    phase by phase; in the sessions' phase, every session a declaration names goes through
    `stopping`, in the order they were named, so the steps after it find what each left. A step
    that raises stops the rest, and what went before it stays gone. Running it again ends the
    same."""
    forgetting = Forgetting(database, stopping, now, today, profile)
    counted = 0
    for phase in Phase:
        if phase is Phase.THE_SESSIONS:
            counted = await _forget_the_sessions(forgetting, also)
        for step in steps(phase, also):
            outcome = step.run(forgetting)
            if inspect.isawaitable(outcome):
                await outcome
    return Forgot(sessions=counted, kept_left_out=forgetting.kept_left_out)


class LeftOnDisk(Exception):
    """The forgotten rows' old bytes are still in the database's files."""


def off_the_disk() -> None:
    """The deleted rows' bytes taken off the disk: a delete leaves them in the database's free
    pages and in the write-ahead log's frames until something overwrites them, and a search
    index keeps a deleted row's words in its segments until they merge. Each index is rebuilt
    from what is left, VACUUM rebuilds the database from its rows alone, and the checkpoint
    writes that into the file and empties the log. On a connection of its own, so it may run off
    the engine's thread; the checkpoint waits out the connection's busy timeout for another
    connection's read to end. Raises LeftOnDisk when VACUUM fails (no room on the disk for its
    copy, another writer) or a read keeps the log from emptying."""
    with closing(open_database()) as database:
        indexes = database.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND sql LIKE '%USING fts5%'"
        ).fetchall()
        try:
            for (index,) in indexes:
                database.execute(f'INSERT INTO "{index}"("{index}") VALUES (\'rebuild\')')
            database.execute("VACUUM")
        except sqlite3.OperationalError as error:
            raise LeftOnDisk(f"the database wasn't rebuilt: {error}") from error
        busy, _, _ = database.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if busy:
            raise LeftOnDisk("another connection's read kept the database's log from emptying")


def steps(phase: Phase, also: tuple[Declaration, ...] = ()) -> list[Step]:
    """The steps of `phase`, in the order they run: the stores' own, then those `also` declares."""
    return [each for each in (*DECLARED, *also) if isinstance(each, Step) and each.phase is phase]


async def _forget_the_sessions(forgetting: Forgetting, also: tuple[Declaration, ...]) -> int:
    """Every session the declarations name, read before any goes; how many are the user's own."""
    named = [each for each in (*DECLARED, *also) if isinstance(each, Sessions)]
    found = [(each, each.of(forgetting.database)) for each in named]
    for _, session_ids in found:
        for session_id in session_ids:
            await forgetting.stopping.forget_session(session_id)
            # A session's forgetting gives the event loop a turn only when it waits on the
            # network (a cloud computer's cleanups, a campaign's pause), so thousands with
            # nothing to wait on held the engine for minutes, its sockets' heartbeats unanswered
            # (ESO-213).
            await asyncio.sleep(0)  # noqa: TID251 - yields to the event loop, waits for nothing
    return sum(len(session_ids) for each, session_ids in found if each.the_users)
