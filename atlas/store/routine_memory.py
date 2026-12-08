"""Routine-scoped continuity and staged progress, bound to the admitted source/task scope."""

import hashlib
import json
import sqlite3
from typing import Any

from atlas.store import execution_cards, routine_automation
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step

_TIMING = frozenset({"cron", "at", "timezone", "research_poll_seconds"})


def watched(trigger: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in trigger.items() if key not in _TIMING}


def scope(instruction: str, watched: dict[str, Any]) -> str:
    definition: list[object] = [instruction, watched, []]
    return hashlib.sha256(json.dumps(definition, sort_keys=True).encode()).hexdigest()


def ensure(database: sqlite3.Connection, routine_id: str, memory_scope: str) -> None:
    """Initialize/adopt compatible history or reset a changed scope in the caller's transaction."""
    prior = database.execute(
        "SELECT scope FROM routine_memory WHERE routine_id=?", (routine_id,)
    ).fetchone()
    adopt = prior is None or prior[0] == ""
    database.execute(
        "INSERT OR IGNORE INTO routine_memory(routine_id,scope) VALUES(?,?)",
        (routine_id, memory_scope),
    )
    database.execute(
        "UPDATE routine_memory SET scope=?,previous_result='',previous_task_id=NULL,"
        "last_success_at=NULL,progress_json='{}',observed_snapshot=NULL,handled_snapshot=NULL "
        "WHERE routine_id=? AND scope<>? AND scope<>''",
        (memory_scope, routine_id, memory_scope),
    )
    if adopt:
        adopt_history(database, routine_id, memory_scope)


def new_baseline(database: sqlite3.Connection, routine_id: str) -> None:
    """The routine's watched sources are read afresh: its next comparison records a baseline."""
    database.execute(
        "UPDATE routine_memory SET observed_snapshot=NULL,handled_snapshot=NULL WHERE routine_id=?",
        (routine_id,),
    )


def carry_scope(
    database: sqlite3.Connection, routine_id: str, old_scope: str, new_scope: str
) -> None:
    """Re-bind existing memory and cards from `old_scope` to `new_scope` without wiping progress."""
    if not old_scope or old_scope == new_scope:
        return
    database.execute(
        "UPDATE routine_memory SET scope=? WHERE routine_id=? AND scope=?",
        (new_scope, routine_id, old_scope),
    )
    database.execute(
        "UPDATE execution_cards SET memory_scope=? WHERE routine_id=? AND memory_scope=?",
        (new_scope, routine_id, old_scope),
    )


def reset(database: sqlite3.Connection, routine_id: str) -> None:
    """Clear a routine's remembered progress, prior result, and baseline snapshot."""
    database.execute(
        "UPDATE routine_memory SET previous_result='',previous_task_id=NULL,"
        "last_success_at=NULL,progress_json='{}',observed_snapshot=NULL,handled_snapshot=NULL "
        "WHERE routine_id=?",
        (routine_id,),
    )


def adopt_history(database: sqlite3.Connection, routine_id: str, memory_scope: str) -> None:
    """Assign only compatible legacy cards and results; caller owns the transaction."""
    for task_id, encoded in database.execute(
        "SELECT task_id,definition_json FROM execution_cards "
        "WHERE routine_id=? AND memory_scope=''",
        (routine_id,),
    ).fetchall():
        definition = json.loads(encoded)
        if not definition.get("instruction"):
            continue
        admitted = scope(
            definition["instruction"],
            watched(definition.get("trigger") or {}),
        )
        if admitted == memory_scope:
            database.execute(
                "UPDATE execution_cards SET memory_scope=? WHERE task_id=?", (memory_scope, task_id)
            )
    previous = database.execute(
        "SELECT t.result,t.id,t.updated_at FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
        "WHERE c.routine_id=? AND c.memory_scope=? AND t.status='completed' "
        "ORDER BY c.scheduled_at DESC,c.rowid DESC LIMIT 1",
        (routine_id, memory_scope),
    ).fetchone()
    database.execute(
        "UPDATE routine_memory SET scope=?,previous_result=?,previous_task_id=?,last_success_at=? "
        "WHERE routine_id=?",
        (
            memory_scope,
            previous[0][:12000] if previous else "",
            previous[1] if previous else None,
            previous[2] if previous else None,
            routine_id,
        ),
    )


def read(database: sqlite3.Connection, routine_id: str) -> dict[str, Any]:
    """The routine's memory in its current scope: its last useful result and progress, and its
    latest unfinished runs, each with how it stands, when it ran (`at`) and its result."""
    row = database.execute(
        "SELECT previous_result,previous_task_id,last_success_at,progress_json,scope "
        "FROM routine_memory WHERE routine_id=?",
        (routine_id,),
    ).fetchone()
    memory: dict[str, Any] = (
        {
            "previous_result": row[0],
            "previous_task_id": row[1],
            "last_success_at": row[2],
            "progress": json.loads(row[3]),
        }
        if row
        else {
            "previous_result": "",
            "previous_task_id": None,
            "last_success_at": None,
            "progress": {},
        }
    )
    memory["unfinished"] = (
        []
        if not row
        else [
            {
                "task_id": r[0],
                "status": r[1],
                "at": r[4],
                "result": r[2][:2000],
                "progress": json.loads(r[3] or "{}"),
            }
            for r in database.execute(
                "SELECT t.id,t.status,t.result,p.progress_json,c.scheduled_at "
                "FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
                "LEFT JOIN routine_progress p ON p.task_id=t.id "
                "WHERE c.routine_id=? AND c.memory_scope=? AND t.status<>'completed' "
                "AND t.id NOT IN (SELECT value FROM json_each(?)) "
                "ORDER BY c.scheduled_at DESC,c.rowid DESC LIMIT 8",
                (routine_id, row[4], json.dumps(memory["progress"].get("resolved_tasks", []))),
            )
        ]
    )
    return memory


def stage(database: sqlite3.Connection, task_id: str, update: dict[str, Any]) -> None:
    """Stage bounded verified evidence; caller must own the task and transaction.

    Raises ValueError rather than discarding a full processed/resolution ledger.
    """
    card = execution_cards.find(database, task_id)
    if card is None or card.routine_id is None:
        raise ValueError("Progress is available only in the owning routine execution.")
    committed = read(database, card.routine_id)["progress"]
    row = database.execute(
        "SELECT progress_json FROM routine_progress WHERE task_id=?", (task_id,)
    ).fetchone()
    progress = json.loads(row[0]) if row else committed
    processed = list(
        dict.fromkeys([*progress.get("processed_items", []), *update.get("processed_items", [])])
    )
    if len(processed) > 10000:
        raise ValueError("Routine processed-item memory is full; narrow this routine's scope.")
    resolved = list(
        dict.fromkeys([*progress.get("resolved_tasks", []), *update.get("resolved_tasks", [])])
    )
    if len(resolved) > 10000:
        raise ValueError("Routine resolution memory is full; narrow this routine's scope.")
    progress = {**progress, **update, "processed_items": processed, "resolved_tasks": resolved}
    database.execute(
        "INSERT INTO routine_progress(task_id,progress_json) VALUES(?,?) ON CONFLICT(task_id) "
        "DO UPDATE SET progress_json=excluded.progress_json",
        (task_id, json.dumps(progress)),
    )


def complete(database: sqlite3.Connection, task_id: str, result: str, now: float) -> None:
    """Commit only after owned successful task completion, in the same caller transaction."""
    card = execution_cards.find(database, task_id)
    if card is None or card.routine_id is None or not card.memory_scope:
        return
    delivered = execution_cards.has_deliverable(database, task_id)
    if delivered or card.visible:
        database.execute("UPDATE routine_progress SET quiet=0 WHERE task_id=?", (task_id,))
    row = database.execute(
        "SELECT scope FROM routine_memory WHERE routine_id=?", (card.routine_id,)
    ).fetchone()
    if row is None or row[0] != card.memory_scope:
        return
    staged = database.execute(
        "SELECT progress_json,quiet FROM routine_progress WHERE task_id=?", (task_id,)
    ).fetchone()
    if staged:
        database.execute(
            "UPDATE routine_memory SET progress_json=? WHERE routine_id=?",
            (staged[0], card.routine_id),
        )
    observation = database.execute(
        "SELECT observation FROM routine_progress WHERE task_id=?", (task_id,)
    ).fetchone()
    if observation and observation[0] is not None:
        database.execute(
            "UPDATE routine_memory SET handled_snapshot=? WHERE routine_id=?",
            (observation[0], card.routine_id),
        )
    quiet = bool(staged and staged[1])
    database.execute(
        "UPDATE routine_memory SET last_success_at=? WHERE routine_id=?", (now, card.routine_id)
    )
    if result and not quiet:
        database.execute(
            "UPDATE routine_memory SET previous_result=?,previous_task_id=? WHERE routine_id=?",
            (result[:12000], task_id, card.routine_id),
        )
    if card.deliver_at is None or card.deliver_at <= now:
        routine_automation.finish_one_off(database, card.routine_id)


def recorded(
    database: sqlite3.Connection, routine_id: str, task_id: str
) -> tuple[dict[str, Any], bool]:
    """What runs before the one doing `task_id` recorded, as its first message carries it, and
    whether it was shortened (`UpdateRoutineProgress` reads them whole)."""
    memory = read(database, routine_id)
    memory["unfinished"] = [each for each in memory["unfinished"] if each["task_id"] != task_id]
    whole = json.dumps(memory)
    memory["progress"] = preview_progress(memory["progress"], 32)
    for attempt in memory["unfinished"]:
        attempt["result"] = attempt["result"][:1000]
        attempt["progress"] = preview_progress(attempt["progress"], 8)
    previous = memory["previous_task_id"]
    shortened = _shortened(json.loads(whole), memory)
    memory["evidence_files"] = (
        []
        if not previous
        else [
            dict(zip(("id", "name"), row, strict=True))
            for row in database.execute(
                "WITH RECURSIVE family(id) AS (SELECT id FROM tasks WHERE id=? UNION ALL "
                "SELECT t.id FROM tasks t JOIN family f ON t.parent_id=f.id) "
                "SELECT id,name FROM published_files WHERE task_id IN (SELECT id FROM family) "
                "LIMIT 16",
                (previous,),
            )
        ]
    )
    return memory, shortened


def _shortened(whole: dict[str, Any], shown: dict[str, Any]) -> bool:
    previews = [shown["progress"], *(attempt["progress"] for attempt in shown["unfinished"])]
    return (
        any(
            preview["more_processed_items"] or preview["more_pending_items"] for preview in previews
        )
        or len(whole["progress"].get("notes", "")) > 1000
        or any(
            len(attempt["result"]) > 1000 or len(attempt["progress"].get("notes", "")) > 1000
            for attempt in whole["unfinished"]
        )
    )


def is_quiet(database: sqlite3.Connection, task_id: str) -> bool:
    row = database.execute(
        "SELECT quiet FROM routine_progress WHERE task_id=?", (task_id,)
    ).fetchone()
    return bool(row and row[0])


def checks(database: sqlite3.Connection, routine_id: str) -> list[dict[str, object]]:
    return [
        {"task_id": row[0], "at": row[1], "outcome": "quiet" if row[2] else "reported"}
        for row in database.execute(
            "SELECT c.task_id,c.scheduled_at,COALESCE(p.quiet,0) "
            "FROM execution_cards c JOIN tasks t ON t.id=c.task_id LEFT JOIN routine_progress p "
            "ON p.task_id=t.id WHERE c.routine_id=? AND t.status='completed' "
            "ORDER BY c.scheduled_at DESC,c.rowid DESC LIMIT 50",
            (routine_id,),
        )
    ]


def preview_progress(progress: dict[str, Any], limit: int) -> dict[str, Any]:
    items = progress.get("processed_items", [])
    pending = progress.get("pending_items", [])
    return {
        "processed_items": items[:limit],
        "more_processed_items": len(items) > limit,
        "pending_items": pending[:limit],
        "more_pending_items": len(pending) > limit,
        "notes": progress.get("notes", "")[:1000],
    }


def summary(database: sqlite3.Connection, routine_id: str) -> dict[str, Any]:
    """Bound repeated ledgers for routine lists; the owning tool can page through full evidence."""
    memory = read(database, routine_id)
    memory["progress"] = preview_progress(memory["progress"], 32)
    for attempt in memory["unfinished"]:
        attempt["progress"] = preview_progress(attempt["progress"], 8)
    return memory


def forget_all(database: sqlite3.Connection) -> None:
    """Forget what every routine remembers and every run's staged progress; each routine keeps its
    scope, so its next run starts afresh instead of adopting its old results again."""
    with transaction(database):
        database.execute(
            "UPDATE routine_memory SET previous_result='',previous_task_id=NULL,"
            "last_success_at=NULL,progress_json='{}',observed_snapshot=NULL,handled_snapshot=NULL"
        )
        database.execute("DELETE FROM routine_progress")


FORGETTING = (
    Step(
        "routine memory",
        Phase.BEFORE_THE_SESSIONS,
        lambda forgetting: forget_all(forgetting.database),
    ),
)
