"""Atlas's own finished work expiring, a loop beside the recovery loop.

See docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md."""

import asyncio
import logging
import sqlite3

from atlas.api.background_loops import passed
from atlas.api.live_sessions import LiveSessions
from atlas.api.task_cleanup import forget_session
from atlas.connections.reach import Using
from atlas.harness.agent import Agent, Clock
from atlas.integrations.cloud_computer import CloudComputer
from atlas.store import desktop_beats, finished_work, trace_outbox, traces
from atlas.store.db import FREE_PAGES_AT_ONCE, give_back_free_pages, run_off_loop

logger = logging.getLogger(__name__)

# Sessions one pass forgets, each in its own transactions.
EACH_PASS = 20
# Runs whose starts one pass forgets, in one transaction.
STARTS_EACH_PASS = 100
# Seconds before the first pass, so an engine starting up does its own work first.
FIRST_WAIT = 60.0
# Seconds between passes while more is due, and once nothing is.
WHILE_DUE = 5.0
EVERY = 3600.0


async def expire(
    database: sqlite3.Connection,
    agent: Agent,
    sessions: LiveSessions,
    computer: CloudComputer | None,
    *,
    using: Using,
    now: float,
    limit: int = EACH_PASS,
    skipped: set[str] | None = None,
) -> int:
    """Forget up to `limit` expired sessions of Atlas's own work, what outlives each kept first;
    how many went. One the database refuses to let go is logged and added to `skipped`, which
    later passes leave out so it never fills them ahead of the rest; the rest go on without it.
    What it stopped and kept before the refusal stays done, and is done again harmlessly when the
    engine next starts and tries it. Running it again forgets only what is still due."""
    passed_over: set[str] = set() if skipped is None else skipped
    expired_ids = await run_off_loop(
        database,
        lambda conn: finished_work.expired(conn, now=now, limit=limit + len(passed_over)),
        read_only=True,
    )
    due = [session_id for session_id in expired_ids if session_id not in passed_over][:limit]
    went = 0
    for session_id in due:
        try:
            finished_work.outlive(database, session_id, now=now)
            await forget_session(database, agent, sessions, computer, session_id, now, using=using)
        except sqlite3.DatabaseError:
            logger.warning(
                "expiring Atlas's finished work skipped session %s until the engine starts again",
                session_id,
                exc_info=True,
            )
            passed_over.add(session_id)
        else:
            went += 1
        await asyncio.sleep(0)  # noqa: TID251 - yields to the event loop, waits for nothing
    if due:
        await reclaim_free_space(database)
    return went


async def forget_starts(
    database: sqlite3.Connection, *, now: float, limit: int = STARTS_EACH_PASS
) -> int:
    """Forget the starts of up to `limit` runs of Atlas's own work past
    `finished_work.START_KEEP_DAYS`, with the texts nothing else names; how many went. Running it
    again forgets only what is still due."""
    due = await run_off_loop(
        database,
        lambda conn: finished_work.starts_due(conn, now=now, limit=limit),
        read_only=True,
    )
    if due:
        await run_off_loop(database, lambda conn: traces.forget_starts(conn, due))
        await reclaim_free_space(database)
    return len(due)


async def _prune_local_traces(database: sqlite3.Connection, *, now: float) -> int:
    """Prune expired side/job model calls, 90-day sessionless desktop beats, and one bounded batch
    of orphaned `trace_texts` off the event loop; returns how many rows went."""
    trace_cutoff = now - finished_work.KEEP_DAYS * 86400.0
    beat_cutoff = now - trace_outbox.KEPT_THERE

    def _prune(conn: sqlite3.Connection) -> int:
        dropped = traces.drop_job_calls_before(conn, trace_cutoff)
        dropped += desktop_beats.drop_sessionless_before(conn, beat_cutoff)
        dropped += traces.drop_unused_texts_batch(conn)
        return dropped

    return await run_off_loop(database, _prune)


async def reclaim_free_space(database: sqlite3.Connection) -> None:
    """Return free pages to the OS incrementally off the event loop, yielding between batches."""
    more = True
    while more:
        more = await run_off_loop(
            database, lambda conn: give_back_free_pages(conn, pages=FREE_PAGES_AT_ONCE)
        )
        await asyncio.sleep(0)  # noqa: TID251 - yields to the event loop, waits for nothing


_give_back_space = reclaim_free_space


async def keep_expiring(
    agent: Agent,
    sessions: LiveSessions,
    database: sqlite3.Connection,
    clock: Clock,
    computer: CloudComputer | None,
    using: Using,
) -> None:
    """The loop: a pass every `WHILE_DUE` seconds while a full pass went, else every `EVERY`. A
    pass that breaks is logged and the next one tries again."""
    await asyncio.sleep(FIRST_WAIT)  # noqa: TID251 - the first pass waits for the engine to settle
    skipped: set[str] = set()
    while True:
        more = False
        try:
            now = clock().timestamp()
            before = len(skipped)
            went = await expire(
                database, agent, sessions, computer, using=using, now=now, skipped=skipped
            )
            forgot = await forget_starts(database, now=now)
            await _prune_local_traces(database, now=now)
            await reclaim_free_space(database)
            more = went + len(skipped) - before == EACH_PASS or forgot == STARTS_EACH_PASS
        except Exception:
            logger.exception("expiring Atlas's finished work failed; the next pass tries again")
        passed()
        await asyncio.sleep(WHILE_DUE if more else EVERY)  # noqa: TID251 - a fixed-interval poll; tests count its passes
