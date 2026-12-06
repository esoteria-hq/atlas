"""The move list the engine sends a cloud computer once, so its old folders move into the home
folder (docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md)."""

import hashlib
import json
import sqlite3
from collections.abc import Collection

from atlas.store import task_folders
from atlas.store.db import transaction

type MoveList = dict[str, list[dict[str, str]]]


def move_list(database: sqlite3.Connection) -> MoveList:
    """Every task and Project the engine knows, as the cloud computer's `/home/move-in` takes them;
    every old task gets its own folder (` (1)` and on for a repeated title)."""
    return {"tasks": _tasks(database), "projects": _projects(database)}


def sole_projects(database: sqlite3.Connection) -> list[tuple[str, str]]:
    """Each Project/routine pair for a routine attached to exactly one Project; several routines
    may share one Project."""
    return database.execute(
        "SELECT MIN(project_id), routine_id FROM routine_projects"
        " GROUP BY routine_id HAVING COUNT(*) = 1"
    ).fetchall()


def acknowledged(database: sqlite3.Connection, computer: str) -> bool:
    return _moved_tasks(database, computer) is not None


def may_have_moved(database: sqlite3.Connection, computer: str, task_id: str) -> bool:
    """Always True until the cloud computer at `computer` acknowledged the move list, then only for
    a task its answer named."""
    moved = _moved_tasks(database, computer)
    return moved is None or task_id in moved


def acknowledge(
    database: sqlite3.Connection,
    computer: str,
    *,
    now: float,
    folders: Collection[str] = (),
    tasks: Collection[str] = (),
) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO home_move_ins"
            " (computer, acknowledged_at, project_folders, moved_tasks) VALUES (?, ?, ?, ?)",
            (computer, now, json.dumps(sorted(folders)), json.dumps(sorted(tasks))),
        )


def moved_folders(database: sqlite3.Connection) -> frozenset[str]:
    """The folders at the home folder's top that old Projects moved to, as the cloud computer named
    them; none before it acknowledged the move."""
    return frozenset(
        folder
        for (folders,) in database.execute("SELECT project_folders FROM home_move_ins")
        for folder in json.loads(folders)
    )


def _moved_tasks(database: sqlite3.Connection, computer: str) -> frozenset[str] | None:
    row = database.execute(
        "SELECT moved_tasks FROM home_move_ins WHERE computer = ?", (computer,)
    ).fetchone()
    return None if row is None else frozenset(json.loads(row[0]))


def _tasks(database: sqlite3.Connection) -> list[dict[str, str]]:
    rows = database.execute(
        "SELECT id, session_id, parent_id FROM tasks ORDER BY created_at, id"
    ).fetchall()
    parents = {task_id: (parent_id, session_id) for task_id, session_id, parent_id in rows}
    titles = dict(database.execute("SELECT id, COALESCE(title, '') FROM sessions").fetchall())
    routines = {
        session_id: (routine_id, name)
        for session_id, routine_id, name in database.execute(
            "SELECT t.session_id, r.id, r.name FROM routine_runs rr"
            " JOIN tasks t ON t.id = rr.task_id JOIN routines r ON r.id = rr.routine_id"
        )
    }
    taken: set[str] = set()
    listed: list[dict[str, str]] = []
    for task_id, _, _ in rows:
        session_id = _root_session(parents, task_id)
        routine = routines.get(session_id)
        owner = routine[0] if routine else session_id
        short = hashlib.sha256(owner.encode()).hexdigest()[:6]
        name = (
            task_folders.safe_name(routine[1])
            if routine
            else task_folders.chat_name(database, session_id, titles.get(session_id))
        ) or f"{'routine' if routine else 'chat'}-{short}"
        listed.append({"task_id": task_id, "name": _free(name, taken)})
    return listed


def _projects(database: sqlite3.Connection) -> list[dict[str, str]]:
    listed: list[dict[str, str]] = []
    for project_id, name in database.execute(
        "SELECT id, name FROM projects ORDER BY created_at, id"
    ):
        if "/" in project_id or project_id.startswith("."):
            continue
        listed.append({"id": project_id, "name": task_folders.safe_name(name) or project_id[:12]})
    return listed


def _root_session(parents: dict[str, tuple[str | None, str]], task_id: str) -> str:
    parent_id, session_id = parents[task_id]
    seen = {task_id}
    while parent_id is not None and parent_id in parents and parent_id not in seen:
        seen.add(parent_id)
        parent_id, session_id = parents[parent_id]
    return session_id


def _free(name: str, taken: set[str]) -> str:
    for number in range(100_000):
        named = task_folders.numbered(name, number)
        if named.lower() not in taken:
            taken.add(named.lower())
            return named
    raise RuntimeError(f"No free name is left for {name!r}.")
