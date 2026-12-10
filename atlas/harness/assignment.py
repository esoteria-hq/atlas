"""A Subagent's assignment, closing its prompt (`subagent_prompt`)."""

import sqlite3
from datetime import UTC, datetime

from atlas.config import rep_timezone
from atlas.store import routines, task_directions, tasks
from atlas.text_security import redact


def instructions(database: sqlite3.Connection, parent: tasks.Task, prompt: str) -> str:
    """The Subagent's assignment from `parent`."""
    lines = [
        f"Your assignment: {prompt}",
        f"Where this comes from: {origin(database, parent)}. This is context for your part, not a "
        "new request.",
    ]
    return "\n".join(lines)


def origin(database: sqlite3.Connection, task: tasks.Task) -> str:
    """Where `task`'s root came from: the routine the user accepted behind a routine's run,
    Atlas's own look at a change behind an event, Atlas's own round, or else the user's own
    words, oldest first."""
    root = tasks.root(database, task)
    if routine := routines.of_task(database, root.id):
        return f"A routine the user accepted: {redact(routine.instruction)}"
    if root.trigger == "event":
        return f"Atlas's own look at a change: {_change(database, root)}"
    if root.trigger == "round":
        return f"Atlas's own round over what the user has going on ({_when(root.created_at)})"
    said = [f"“{redact(text)}”" for text in task_directions.rep_instructions(database, root)]
    return "The user asked: " + ", then ".join(said)


def _change(database: sqlite3.Connection, root: tasks.Task) -> str:
    row = database.execute(
        "SELECT source, resource, occurred_at FROM proactive_observations WHERE task_id=?"
        " ORDER BY received_at DESC LIMIT 1",
        (root.id,),
    ).fetchone()
    if row is None:
        return f"{redact(root.instruction)} ({_when(root.created_at)})"
    source, resource, seen = row
    return f"{source} {resource}, seen {_when(seen)}"


def _when(moment: float) -> str:
    zone = rep_timezone()
    local = datetime.fromtimestamp(moment, zone or UTC)
    return f"{local:%Y-%m-%d %H:%M} ({zone.key if zone else 'UTC'})"
