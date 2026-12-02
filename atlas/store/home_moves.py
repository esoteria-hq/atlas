"""The move list the engine sends a cloud computer once, so its old folders move into the
home folder: each task, with its folder's name in `~/earlier/`, and each Project, which moves to
`~/<project name>/`. Which routines take their one Project's folder, whether a cloud computer
acknowledged the move, which tasks' old folders it moved, and the folders it moved the Projects
to (docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md).

The Project tables are read only here; a later release drops them once every cloud computer
has moved in."""

import hashlib
import json
import sqlite3
from collections.abc import Collection

from atlas.store import task_folders
from atlas.store.db import transaction

type MoveList = dict[str, list[dict[str, str]]]


def move_list(database: sqlite3.Connection) -> MoveList:
    """Every task and Project the engine knows, as the cloud computer's `/home/move-in` takes
    them. Every old task gets its own folder (` (1)` and on for a repeated title), so its old
    paths still identify its own files even when another task wrote the same names."""
    return {"tasks": _tasks(database), "projects": _projects(database)}


def sole_projects(database: sqlite3.Connection) -> list[tuple[str, str]]:
    """Each Project/routine pair for a routine attached to exactly one Project. Several routines
    may take the same Project's moved folder as their task folder."""
    return database.execute(
        "SELECT MIN(project_id), routine_id FROM routine_projects"
        " GROUP BY routine_id HAVING COUNT(*) = 1"
    ).fetchall()


def acknowledged(database: sqlite3.Connection, computer: str) -> bool:
    """Whether the cloud computer at `computer` acknowledged the move list."""
    return _moved_tasks(database, computer) is not None


def may_have_moved(database: sqlite3.Connection, computer: str, task_id: str) -> bool:
    """Whether the task `task_id` may have old `work/` and `downloads/` folders the cloud computer
    at `computer` moved: always until it acknowledged the move list, and then only for a task its
    answer named. Any other task's are in its task folder and the home folder's `~/downloads/`."""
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
    """The cloud computer at `computer` acknowledged the move list, moving the Projects to
    `folders` at its home folder's top and the old folders of `tasks`, as its answer named
    them."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO home_move_ins"
            " (computer, acknowledged_at, project_folders, moved_tasks) VALUES (?, ?, ?, ?)",
            (computer, now, json.dumps(sorted(folders)), json.dumps(sorted(tasks))),
        )


def moved_folders(database: sqlite3.Connection) -> frozenset[str]:
    """The folders at the home folder's top that old Projects moved to, exactly as the cloud
    computer named them (`Acme`, `Downloads (1)`); none before it acknowledged the move."""
    return frozenset(
        folder
        for (folders,) in database.execute("SELECT project_folders FROM home_move_ins")
        for folder in json.loads(folders)
    )


def _moved_tasks(database: sqlite3.Connection, computer: str) -> frozenset[str] | None:
    """The tasks whose old folders the cloud computer at `computer` moved; None before it
    acknowledged the move list."""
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
    """The session of the root task of `task_id`'s family, up its parents."""
    parent_id, session_id = parents[task_id]
    seen = {task_id}
    while parent_id is not None and parent_id in parents and parent_id not in seen:
        seen.add(parent_id)
        parent_id, session_id = parents[parent_id]
    return session_id


def _free(name: str, taken: set[str]) -> str:
    """`name`, or the first `name (N)` not taken (ignoring case), now taken."""
    for number in range(100_000):
        named = task_folders.numbered(name, number)
        if named.lower() not in taken:
            taken.add(named.lower())
            return named
    raise RuntimeError(f"No free name is left for {name!r}.")
