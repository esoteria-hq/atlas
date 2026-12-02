"""Pausing a task's whole family when an allowance runs out or its routine is paused: what each
pause fences and what it leaves as it is."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import waits
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS
from atlas.store.notifications import record as record_notice
from atlas.store.tasks import Task, paused_on_the_rep, queue_revocation


@dataclass(frozen=True)
class _Pause:
    # The waits it leaves as they are.
    leaves: frozenset[waits.Wait]
    # Whether a run in the middle of its turn finishes it and stops at its next one
    # (`stops_at_its_turn`) rather than being fenced where it is.
    between_turns: bool


# An allowance used up (the month's cloud computer hours, an app's usage limit) fences only
# Atlas's own work, leaving all work held aside (`waits.SET_ASIDE`), and never mid-turn: Grok
# Bot's cap "does not stop a Bot in the middle of a run". A routine's pause leaves less
# (`waits.KEPT_BY_A_ROUTINE_PAUSE`).
_PAUSES: dict[str, _Pause] = {
    **{allowance: _Pause(waits.SET_ASIDE, between_turns=True) for allowance in waits.ALLOWANCES},
    "routine-pause": _Pause(waits.KEPT_BY_A_ROUTINE_PAUSE, between_turns=False),
}
_BETWEEN_TURNS = frozenset(reason for reason, pause in _PAUSES.items() if pause.between_turns)


def suspend_family(
    database: sqlite3.Connection,
    task_id: str,
    reason: Literal["budget", "quota", "routine-pause"],
    *,
    now: float,
) -> list[str]:
    """Fence family work at an allowance boundary, retaining pending step receipts; the ids
    fenced. A run a `between_turns` pause meets mid-turn is only marked with the wait, and stops
    at its next turn."""
    pause = _PAUSES[reason]
    leaves = sorted(pause.leaves)
    with transaction(database):
        rows = database.execute(
            "WITH RECURSIVE family(id) AS (SELECT ? UNION ALL SELECT t.id FROM tasks t "
            "JOIN family f ON t.parent_id=f.id) SELECT id,status='running' AND lease_until>? "
            "FROM tasks WHERE id IN (SELECT id FROM family) "
            f"AND status IN {TASKS.sql('unfinished')} "
            "AND (status!='waiting' OR wait_reason IS NULL OR wait_reason NOT IN "
            f"({','.join('?' * len(leaves))}))",
            (task_id, now, *leaves),
        ).fetchall()
        ids = [each for each, mid_turn in rows if not (mid_turn and pause.between_turns)]
        database.executemany(
            "UPDATE tasks SET wait_reason=? WHERE id=?",
            [(reason, each) for each, _ in rows if each not in ids],
        )
        for each in ids:
            queue_revocation(database, each)
        database.executemany(
            "UPDATE tasks SET status='waiting',wait_reason=?,owner=NULL,epoch=epoch+1,"
            "lease_until=0,updated_at=? WHERE id=?",
            [(reason, now, each) for each in ids],
        )
        for each in ids:
            record_notice(database, each, now)
        if task_id in ids:
            paused_on_the_rep(database, task_id, reason, now)
    return ids


def stops_at_its_turn(database: sqlite3.Connection, task: Task) -> bool:
    """Whether `task`'s run was paused mid-turn (`suspend_family`) and stops before its next
    model call; its run's end leaves it waiting so, with its card and notice (`tasks.finish`)."""
    row = database.execute(
        "SELECT wait_reason FROM tasks WHERE id=? AND status='running'", (task.id,)
    ).fetchone()
    return bool(row) and row[0] in _BETWEEN_TURNS
