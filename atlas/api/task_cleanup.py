"""Revoke task families before deletion; retry cloud cleanup and owed Stops without waking a
sleeping machine, nor knocking on one the broker wakes once a call found it asleep and no word of
it being ready came since, and give an owed Stop up rather than try it forever."""

import asyncio
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta

from atlas.api import coding_job_stops
from atlas.api.live_sessions import LiveSessions
from atlas.approvals import sales_quotes
from atlas.connections import campaign_controls
from atlas.connections.reach import Using
from atlas.harness import sent_pictures
from atlas.harness.agent import Agent
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_answers import Asleep, StopRefused, Unreachable
from atlas.store import campaigns, comebacks, message_files, owed_mac_coding_stops, tasks
from atlas.store import sessions as stored
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

# An owed Stop that fails for a reason that may clear is tried at most this often, waiting this
# long after its first failure and twice as long after each one after, never longer than the
# last: a bounded retry.
STOP_TRIES = 5
FIRST_WAIT = 5.0
LONGEST_WAIT = 60.0

# Owed Stops and cleanups in flight at once: all a delete's own cleanups, and the upkeep's width.
# The machine answers one in about a millisecond, so the engine's wait on each is its trip there
# and back.
AT_ONCE = 8
# Seconds of each upkeep pass spent sending owed Stops, and as many sending owed cleanups, so the
# queues a reset leaves drain in minutes without holding up its renewals and metering for long.
PASS_BUDGET = 5.0


@dataclass(frozen=True)
class Budget:
    """How long one upkeep pass keeps starting owed Stops or cleanups, read on the upkeep's own
    `clock`: none starts once `PASS_BUDGET` seconds have passed since it began, and those in
    flight then run past it, up to one more answer each."""

    clock: Callable[[], datetime]

    def spent_from_now(self) -> Callable[[], bool]:
        """A check of whether the budget, starting now, is spent."""
        ends = self.clock() + timedelta(seconds=PASS_BUDGET)

        def spent() -> bool:
            return self.clock() >= ends

        return spent


async def forget_session(
    database: sqlite3.Connection,
    agent: Agent,
    sessions: LiveSessions,
    computer: CloudComputer | None,
    session_id: str,
    now: float,
    *,
    using: Using,
) -> None:
    """Delete a stored session as the user's Delete does: stop and revoke its task families, settle
    its paid Sales quotes, then delete its messages and saved results and the files sent in it,
    and drop it from the live registry and the pictures kept for it (`sent_pictures`). An Open
    item whose due check a Comeback there took is checked again (`comebacks.hand_back`)."""
    held = comebacks.leaving(database, session_id)
    for task in tasks.list_tasks(database, session_id):
        if tasks.find(database, task.id):
            await delete_task(
                database,
                agent,
                sessions,
                computer,
                task.id,
                now,
                using=using,
                preserve_routines=True,
            )
    sales_quotes.settle_chat(database, session_id, now=now)
    stored.delete_session(database, session_id, now=now)
    message_files.delete_session(database, session_id)
    comebacks.hand_back(database, held, now=now)
    agent.status_lines.clear(session_id)
    sessions.forget(session_id)
    sent_pictures.forget(session_id)


async def revoke_stopped(
    computer: CloudComputer, database: sqlite3.Connection, task: tasks.Task
) -> None:
    """Tell the cloud computer `task` stopped, and the Chrome it carries on in at the epoch it
    browsed there (`tasks.borrowed_browser`), within a second each. Never raises: `tasks.stop`
    queued both for `retry_revocations`."""
    owner = tasks.borrowed_browser(database, task)
    revocations = [
        Asker(task.session_id, task.trigger, task.id, task.epoch),
        *(
            [Asker(owner.session_id, owner.trigger, owner.id, owner.epoch, browser_only=True)]
            if owner
            else []
        ),
    ]
    for asker in revocations:
        with suppress(CloudComputerError, TimeoutError):
            async with asyncio.timeout(1):
                await computer.revoke_task(asker)


async def delete_task(
    database: sqlite3.Connection,
    agent: Agent,
    sessions: LiveSessions,
    computer: CloudComputer | None,
    task_id: str,
    now: float,
    *,
    using: Using,
    preserve_routines: bool = False,
) -> bool:
    """Delete a task as the user's Delete does: first stop it as Stop does, its campaigns and their
    provider queues included, since deleting the task takes away the Stop button with it, and
    a hand-over under it ends with it."""
    ids = tasks.stop(database, task_id, now=now, cancel_routines=not preserve_routines)
    if not ids:
        return False
    campaign_ids = campaigns.stop_tasks(database, ids, now=now)
    agent.stop_descendants(task_id)
    family = [task for each in ids if (task := tasks.find(database, each))]
    with transaction(database):
        database.executemany(
            "INSERT INTO task_cleanup(task_id,session_id,trigger,epoch) VALUES(?,?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET epoch=MAX(epoch,excluded.epoch),retry_at=0",
            [(t.id, t.session_id, t.trigger, t.epoch) for t in family],
        )
    for task in family:
        agent.status_lines.clear(task.session_id)
        if session := sessions.get(task.session_id):
            session.interrupt()
            await session.aclose()
    for campaign_id in campaign_ids:
        await campaign_controls.pause(campaign_id, using)
    await coding_job_stops.send(database, computer, None, now)
    with transaction(database):
        owed_mac_coding_stops.keep(database, ids)
        _preserve_chained_browser_epoch(database, task_id)
        database.execute("DELETE FROM tasks WHERE id=?", (task_id,))
    for task in family:
        if not tasks.list_tasks(database, task.session_id):
            sales_quotes.settle_chat(database, task.session_id, now=now)
            stored.delete_session(database, task.session_id, now=now)
            sessions.forget(task.session_id)
            sent_pictures.forget(task.session_id)
    await retry_cleanup(database, computer, now)
    return True


def _preserve_chained_browser_epoch(database: sqlite3.Connection, task_id: str) -> None:
    """When deleting a middle top-level task in a chat, carry its epoch into the next top-level
    sibling so `tasks.browser_owner`'s epoch sum never drops for later messages."""
    row = database.execute(
        "SELECT rowid, session_id, parent_id, epoch FROM tasks WHERE id=?",
        (task_id,),
    ).fetchone()
    if row is None or row[2] is not None:
        return
    rowid, session_id, _, epoch = int(row[0]), str(row[1]), row[2], int(row[3])
    if epoch <= 0:
        return
    later = database.execute(
        "SELECT id, epoch FROM tasks WHERE session_id=? AND parent_id IS NULL "
        "AND rowid>? ORDER BY rowid LIMIT 1",
        (session_id, rowid),
    ).fetchone()
    if later is None:
        return
    earlier = database.execute(
        "SELECT 1 FROM tasks WHERE session_id=? AND parent_id IS NULL AND rowid<? LIMIT 1",
        (session_id, rowid),
    ).fetchone()
    if earlier is None:
        return
    next_id, next_epoch = str(later[0]), int(later[1])
    database.execute(
        "UPDATE tasks SET epoch=? WHERE id=?",
        (min(next_epoch + epoch, tasks.HIGHEST_EPOCH), next_id),
    )


async def retry_cleanup(
    database: sqlite3.Connection,
    computer: CloudComputer | None,
    now: float,
    *,
    budget: Budget | None = None,
) -> None:
    """Send the cleanups of deleted tasks due by `now` by `budget` (`_send_each`), each failure
    waiting longer. One waiting for the machine to wake isn't tried and doesn't count."""
    if computer is None:
        return
    due = database.execute(
        "SELECT task_id,session_id,trigger,epoch,attempts FROM task_cleanup "
        "WHERE retry_at<=? ORDER BY retry_at LIMIT ?",
        (now, _how_many(budget)),
    ).fetchall()

    async def send(row: tuple[str, str, str, int, int]) -> bool:
        task_id, session_id, trigger, epoch, attempts = row
        try:
            await computer.delete_task(Asker(session_id, trigger, task_id, epoch))
        except Asleep:
            return False
        except CloudComputerError:
            with transaction(database):
                database.execute(
                    "UPDATE task_cleanup SET attempts=attempts+1,retry_at=? WHERE task_id=?",
                    (now + min(300, 2 ** min(attempts + 1, 8)), task_id),
                )
        else:
            with transaction(database):
                database.execute("DELETE FROM task_cleanup WHERE task_id=?", (task_id,))
        return True

    await _send_each(due, send, budget)


async def _send_each[Row](
    rows: Sequence[Row], send: Callable[[Row], Awaitable[bool]], budget: Budget | None
) -> None:
    pending = iter(rows)
    spent = _never_spent if budget is None else budget.spent_from_now()
    asleep = False

    async def lane() -> None:
        nonlocal asleep
        while not asleep and not spent():
            row = next(pending, None)
            if row is None:
                return
            asleep = not await send(row)

    try:
        async with asyncio.TaskGroup() as lanes:
            for _ in range(AT_ONCE):
                lanes.create_task(lane())
    except ExceptionGroup as failed:
        raise failed.exceptions[0] from failed


def _never_spent() -> bool:
    return False


def _how_many(budget: Budget | None) -> int:
    return AT_ONCE if budget is None else -1


async def retry_revocations(
    database: sqlite3.Connection,
    computer: CloudComputer | None,
    *,
    now: float,
    budget: Budget | None = None,
) -> None:
    """Send the owed Stops due by `now` by `budget` (`_send_each`). No Stop is tried forever: one
    the machine refuses is given up at once, one that fails otherwise after `STOP_TRIES`, each
    wait longer. One waiting for the machine to wake isn't tried and doesn't count."""
    if computer is None:
        return
    rows = database.execute(
        "SELECT r.task_id,r.epoch,r.session_id,r.trigger,COALESCE(t.tries,0),"
        "COALESCE(r.epoch>k.epoch,0) "
        "FROM task_revocations r LEFT JOIN task_revocation_tries t USING(task_id,epoch) "
        "LEFT JOIN tasks k ON k.id=r.task_id "
        "WHERE COALESCE(t.retry_at,0)<=? LIMIT ?",
        (now, _how_many(budget)),
    ).fetchall()

    async def send(row: tuple[str, int, str, str, int, int]) -> bool:
        task_id, epoch, session_id, trigger, tries, browser_only = row
        try:
            await computer.revoke_task(
                Asker(session_id, trigger, task_id, epoch, browser_only=bool(browser_only))
            )
        except Asleep:
            return False
        except Unreachable:
            return True
        except StopRefused as refused:
            logger.warning(
                "gave up the cloud Stop of task %s (epoch %s): the cloud computer refused it "
                "(HTTP %s)",
                task_id,
                epoch,
                refused.status,
            )
        except CloudComputerError:
            if tries + 1 < STOP_TRIES:
                _try_again(database, task_id, epoch, tries + 1, now)
                return True
            logger.warning(
                "gave up the cloud Stop of task %s (epoch %s) after %s tries",
                task_id,
                epoch,
                STOP_TRIES,
            )
        with transaction(database):
            database.execute(
                "DELETE FROM task_revocations WHERE task_id=? AND epoch=?", (task_id, epoch)
            )
        return True

    await _send_each(rows, send, budget)


def _try_again(
    database: sqlite3.Connection, task_id: str, epoch: int, tries: int, now: float
) -> None:
    wait = min(LONGEST_WAIT, FIRST_WAIT * 2 ** (tries - 1))
    with transaction(database):
        database.execute(
            "INSERT INTO task_revocation_tries(task_id,epoch,tries,retry_at) VALUES(?,?,?,?) "
            "ON CONFLICT(task_id,epoch) DO UPDATE SET tries=excluded.tries,"
            "retry_at=excluded.retry_at",
            (task_id, epoch, tries, now + wait),
        )
