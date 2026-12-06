"""Where a promise the user asked Atlas to keep stands, read from what its chat stored."""

import json
import sqlite3
from collections.abc import Sized
from typing import Any, Literal, cast

from atlas.card_kinds import kinds_where
from atlas.store import tasks
from atlas.store.lifecycles import TASKS
from atlas.store.waits import WAIT_MEANINGS
from atlas.tool_names import current_name
from atlas.tools.acts import acts, made_or_sent

type Filed = Literal["pending", "waiting", "done", "failed"]

_ATLAS_ON_IT = frozenset({"working", "held"})


def filed_state(database: sqlite3.Connection, task_id: str | None) -> Filed | None:
    """Where the promise whose task is `task_id` stands; None when Atlas wasn't asked."""
    task = tasks.find(database, task_id) if task_id else None
    if task is None:
        return None
    latest = tasks.latest_top_level(database, task.session_id) or task
    sessions = tasks.family_sessions(database, task)
    cards = _card_statuses(database, sessions)
    if _at_work(latest) or "sending" in cards:
        return "pending"
    if "pending" in cards or latest.status == "waiting":
        return "waiting"
    if "sent" in cards or _made_or_sent(database, sessions):
        return "done"
    if latest.status in TASKS.group("not_done"):
        return "failed"
    return "waiting"


def _at_work(task: tasks.Task) -> bool:
    if task.status in TASKS.group("going"):
        return True
    return task.status == "waiting" and WAIT_MEANINGS.get(task.wait_reason or "") in _ATLAS_ON_IT


def _card_statuses(database: sqlite3.Connection, sessions: list[str]) -> set[str]:
    on_the_way = sorted(kinds_where(lambda each: each.on_the_way))
    rows = database.execute(
        f"SELECT DISTINCT status FROM approvals WHERE session_id IN ({_marks(sessions)})"
        f" AND kind NOT IN ({_marks(on_the_way)})",
        (*sessions, *on_the_way),
    )
    return {row[0] for row in rows}


def _made_or_sent(database: sqlite3.Connection, sessions: list[str]) -> bool:
    rows = database.execute(
        "SELECT s.name, s.arguments, s.output FROM task_steps s JOIN tasks t ON t.id = s.task_id"
        f" WHERE t.session_id IN ({_marks(sessions)}) AND s.status = 'completed'",
        sessions,
    )
    for stored_name, arguments, output in rows:
        name = current_name(stored_name)
        if not made_or_sent(name) or "error" in _object(output):
            continue
        if acts(name, _object(arguments)):
            return True
    return False


def _object(text: str | None) -> dict[str, Any]:
    try:
        found: object = json.loads(text or "{}")
    except json.JSONDecodeError:
        return {}
    return cast(dict[str, Any], found) if isinstance(found, dict) else {}


def _marks(values: Sized) -> str:
    return ",".join("?" * len(values))
