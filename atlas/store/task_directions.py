"""The directions the user gave a task, which are its authority: their request, corrections,
answers and Continue, each with when it was given, oldest first (`task_authority` rows)."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import round_started
from atlas.store.db import transaction
from atlas.store.tasks import Task

type InputKind = Literal["typed", "spoken"]


def rep_instructions(database: sqlite3.Connection, task: Task) -> list[str]:
    """The rep's directions, oldest first; a task stored before they were recorded has its
    instruction, unless Atlas's own words started it (a wake-up's), which are none."""
    rows = database.execute(
        "SELECT instruction FROM task_authority WHERE task_id=? ORDER BY id", (task.id,)
    ).fetchall()
    if rows:
        return [row[0] for row in rows]
    return [] if _from_atlas(database, task) else [task.instruction]


def _from_atlas(database: sqlite3.Connection, task: Task) -> bool:
    """Whether Atlas's own words started `task`, not the user's."""
    row = database.execute(
        "SELECT 1 FROM messages WHERE id=? AND json_extract(display_metadata,'$.from_atlas')",
        (task.message_id,),
    ).fetchone()
    return row is not None


@dataclass(frozen=True)
class Direction:
    """One authenticated direction, when and how the user gave it. Modality is not model text."""

    text: str
    created_at: float
    input_kind: InputKind


def user_directions(
    database: sqlite3.Connection, task: Task, *, began_with_theirs: bool
) -> list[Direction]:
    """The user's own authenticated directions for `task`, oldest first: its authority rows
    (their request, corrections, answers, Continue). Unless the task began with the user's words
    (`began_with_theirs`: their chat or Compose request, their follow-up on a card), the
    instruction it began with is Atlas's or a routine's and is left out. Such a task with no rows
    has its instruction alone."""
    rows = database.execute(
        "SELECT instruction,created_at,input_kind FROM task_authority WHERE task_id=? ORDER BY id",
        (task.id,),
    ).fetchall()
    if not rows:
        # Atlas's own words (a click on a chat card waking it) are never the user's direction.
        theirs = began_with_theirs and not _from_atlas(database, task)
        return [Direction(task.instruction, task.created_at, "spoken")] if theirs else []
    directions = [Direction(text, at, kind) for text, at, kind in rows]
    if not began_with_theirs and directions and directions[0].text == task.instruction:
        directions = directions[1:]
    return directions


def add_authority(
    database: sqlite3.Connection,
    task_id: str,
    instruction: str,
    *,
    now: float,
    input_kind: InputKind = "typed",
) -> None:
    """Record authenticated direction, atomically reconsider the routine's quiet delivery, start
    the Check-in count again and make the work, if the Round started it, the user's
    (`round_started.directed_by_the_user`)."""
    with transaction(database):
        database.execute("UPDATE routine_progress SET quiet=0 WHERE task_id=?", (task_id,))
        database.execute("UPDATE tasks SET calls_since_direction=0 WHERE id=?", (task_id,))
        database.execute(
            "INSERT INTO task_authority (task_id,instruction,created_at,input_kind)"
            " VALUES (?,?,?,?)",
            (task_id, instruction, now, input_kind),
        )
        round_started.directed_by_the_user(database, task_id)
