"""A routine's runs on Routines: which of them a list carries, each run's heading and words, the
start of a finished run's words for a list, and the whole of one run's for its row opened
(`routine.run_words`)."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from atlas.api.contracts.routines import (
    RoutineCheck,
    RoutineRunsListed,
    RoutineRunWords,
    RoutineRunWordsParams,
    RoutineRunWordsResult,
    RoutineRunWordsShown,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.rpc_errors import RpcError
from atlas.store import routine_memory, routines, tasks

if TYPE_CHECKING:
    from atlas.api.routines import Connection


def runs_shown(
    connection: sqlite3.Connection, routine_id: str, which: RoutineRunsListed
) -> tuple[list[tasks.Task], bool, list[RoutineCheck]]:
    """The routine's runs a list asked for, whether that left any out, and what they found."""
    checks = [
        RoutineCheck.model_validate(check)
        for check in routine_memory.checks(connection, routine_id)
    ]
    if which == "all":
        return routines.runs(connection, routine_id), False, checks
    runs, left_out = routines.newest_runs(connection, routine_id)
    kept = {task.id for task in runs}
    return runs, left_out, [check for check in checks if check.task_id in kept]


def documents_of(connection: sqlite3.Connection, task_ids: list[str]) -> dict[str, str]:
    """The document each of these runs wrote, by task id: a brief's, the one still standing."""
    if not task_ids:
        return {}
    marks = ",".join("?" * len(task_ids))
    return {
        task_id: identity
        for task_id, identity in connection.execute(
            f"SELECT task_id, id FROM briefs WHERE task_id IN ({marks}) AND stale=0", task_ids
        )
    }


_START = 280


def words_of(
    connection: sqlite3.Connection,
    routine: routines.Routine,
    runs: list[tasks.Task],
    shown: RoutineRunWordsShown = "whole",
) -> dict[str, RoutineRunWords]:
    """What each of these runs said, by task id: its card's heading when the run gave it one (a
    card keeps the routine's name until then) and its card's words, else its result; with
    "start", only the start of a finished run's words. A run still going keeps them whole: its
    row's outcome says them."""
    if not runs:
        return {}
    marks = ",".join("?" * len(runs))
    cards = {
        task_id: (title, communication)
        for task_id, title, communication in connection.execute(
            f"SELECT task_id,title,communication FROM execution_cards WHERE task_id IN ({marks})",
            [task.id for task in runs],
        )
    }
    words: dict[str, RoutineRunWords] = {}
    for task in runs:
        title, communication = cards.get(task.id, (None, None))
        text = (communication or task.result or "").strip()
        cut = shown == "start" and tasks.terminal(task) and len(text) > _START
        words[task.id] = RoutineRunWords(
            heading=title if title and title != routine.name else None,
            text=text[:_START] if cut else text,
            cut=cut,
        )
    return words


async def run_words(connection: Connection, params: RoutineRunWordsParams) -> RoutineRunWordsResult:
    """What one of the routine's runs said, whole, for its row opened on Routines."""
    routine = routines.find(connection.database, params.routine_id)
    task = tasks.find(connection.database, params.task_id)
    ran = connection.database.execute(
        "SELECT 1 FROM routine_runs WHERE routine_id=? AND task_id=?",
        (params.routine_id, params.task_id),
    ).fetchone()
    if routine is None or task is None or ran is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That run is no longer kept.")
    return RoutineRunWordsResult(words=words_of(connection.database, routine, [task])[task.id])
