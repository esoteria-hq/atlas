"""The runs that worked on an Open item, newest first, as its block's Work so far line names them
(.scratch/acts-ahead/issues/03-an-item-points-to-the-work-done-on-it.md): each by its session, for
a later run to open with ReadTranscript when the detail matters, never a record of what it found.
A run is a root task, its Subagents folded in, that wrote the item, opened it, owns a card on it,
carries such a card on, or ran its check, named once per session (a chat's several turns are one
transcript); one whose session expired is gone from the store, so it is not listed."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from atlas import card_kinds
from atlas.store import run_kind
from atlas.store.lifecycles import TASKS

# The newest runs the line names; it says how many older ones it left out.
MOST = 3

# What kind of run each was, in the project's words (GLOSSARY.md).
_KINDS: dict[str, str] = {
    "wake_up": "Wake-up",
    "open_item_check": "check",
    "atlas_own": "follow-up",
    "connection_assessment": "Connection assessment",
    "first_discovery": "first discovery",
    "round": "Round",
    "tidy_up": "tidy-up",
    "chat": "chat",
    "compose": "Compose",
    "discussion": "discussion of a card",
    "brief_discussion": "discussion of a brief",
    "routine_run": "routine run",
    "brief": "brief",
}
# How a finished run came out for the user (`run_outcomes`), in a few words.
_OUTCOMES = {
    "card shown": "card shown",
    "card held": "card held",
    "card refused": "card refused",
    "quiet": "finished quietly",
    "waiting": "waiting on the user",
    "fenced": "stopped",
    "stopped": "stopped",
    "failed": "failed",
    "stuck": "stuck",
}
# A run with no outcome (the user's chat, Compose, a discussion), by its task's status.
_STATUSES = {
    "waiting": "waiting",
    "completed": "finished",
    "failed": "failed",
    "stopped": "stopped",
}
_DRAFTS = tuple(sorted(card_kinds.in_family("draft")))

# The root tasks of every run on the item: what wrote it (`open_item_history`), what opened it,
# what owns or carries on a card on it, and its check's runs.
_ROOTS = """
WITH RECURSIVE touched(id) AS (
  SELECT task_id FROM open_item_history WHERE item_id=:item AND task_id IS NOT NULL
  UNION SELECT origin_task_id FROM open_items WHERE id=:item AND origin_task_id IS NOT NULL
  UNION SELECT task_id FROM execution_cards WHERE open_item_id=:item
  UNION SELECT f.task_id FROM execution_followups f
    JOIN execution_cards c ON c.task_id=f.execution_id WHERE c.open_item_id=:item
  UNION SELECT r.task_id FROM routine_runs r JOIN open_item_checks k ON k.routine_id=r.routine_id
    WHERE k.item_id=:item AND r.task_id IS NOT NULL
),
up(id, parent_id) AS (
  SELECT t.id, t.parent_id FROM tasks t WHERE t.id IN touched
  UNION SELECT t.id, t.parent_id FROM tasks t JOIN up ON t.id=up.parent_id
)
SELECT t.id, t.session_id, t.toolset, t.subagent_type, t.status, t.created_at
FROM tasks t JOIN sessions s ON s.id=t.session_id
WHERE t.parent_id IS NULL AND t.id IN (SELECT id FROM up WHERE parent_id IS NULL)
ORDER BY t.created_at DESC, t.id
"""
_FAMILY = (
    "WITH RECURSIVE family(id, session_id) AS (SELECT id, session_id FROM tasks WHERE id=:root "
    "UNION SELECT t.id, t.session_id FROM tasks t JOIN family f ON t.parent_id=f.id)"
)


@dataclass(frozen=True)
class Run:
    """One run on the item: its session, kind, when it started, how it ended and what it left."""

    session_id: str
    kind: str
    started_at: float
    ending: str
    files: int
    drafts: int

    def entry(self, when: Callable[[float], str]) -> str:
        left = [
            *([_count(self.files, "file")] if self.files else []),
            *([_count(self.drafts, "mailbox draft")] if self.drafts else []),
        ]
        what = f", left {' and '.join(left)}" if left else ""
        return (
            f"{self.kind} {when(self.started_at)}, {self.ending}{what} (session {self.session_id})"
        )


@dataclass(frozen=True)
class WorkSoFar:
    """The newest runs on an item, newest first, and how many older ones are left out."""

    runs: tuple[Run, ...]
    older: int

    def line(self, when: Callable[[float], str]) -> str:
        """The Work so far line's value: each run's entry, separated by ;, or none."""
        entries = [run.entry(when) for run in self.runs]
        if self.older:
            entries.append(f"{self.older} older left out")
        return "; ".join(entries) or "none"


def of(database: sqlite3.Connection, item_id: str, *, reader: str | None = None) -> WorkSoFar:
    """The item's runs as its Work so far line names them, one per session (its newest), without
    the session of the task `reader`'s root (the run reading the block, a Subagent's being its
    root's)."""
    seen = {_root_session(database, reader) if reader else None}
    rows: list[tuple[str, str, str, str | None, str, float]] = []
    for row in database.execute(_ROOTS, {"item": item_id}).fetchall():
        if row[1] not in seen:
            seen.add(row[1])
            rows.append(row)
    runs = tuple(_run(database, *row) for row in rows[:MOST])
    return WorkSoFar(runs, max(0, len(rows) - MOST))


def _run(
    database: sqlite3.Connection,
    root: str,
    session_id: str,
    toolset: str,
    subagent_type: str | None,
    status: str,
    created_at: float,
) -> Run:
    kind = run_kind.kind_of(toolset, subagent_type).name
    files, drafts, waiting = database.execute(
        f"{_FAMILY} SELECT "
        "(SELECT count(*) FROM published_files WHERE task_id IN (SELECT id FROM family)),"
        "(SELECT count(*) FROM saved_drafts WHERE session_id IN (SELECT session_id FROM family)),"
        "(SELECT group_concat(kind) FROM approvals WHERE status='pending'"
        " AND session_id IN (SELECT session_id FROM family))",
        {"root": root},
    ).fetchone()
    return Run(
        session_id,
        _KINDS.get(kind, "run"),
        created_at,
        _ending(database, root, status, str(waiting or "").split(",")),
        files,
        drafts,
    )


def _ending(database: sqlite3.Connection, root: str, status: str, waiting: list[str]) -> str:
    if status in TASKS.group("going"):
        return "still working"
    if any(kind in _DRAFTS for kind in waiting):
        return "draft waiting"
    if any(waiting):
        return "approval waiting"
    outcome = database.execute(
        "SELECT outcome FROM runs WHERE task_id=? AND outcome IS NOT NULL "
        "ORDER BY started_at DESC, rowid DESC LIMIT 1",
        (root,),
    ).fetchone()
    if outcome is not None:
        return _OUTCOMES.get(str(outcome[0]), str(outcome[0]))
    return _STATUSES.get(status, status)


def _root_session(database: sqlite3.Connection, task_id: str) -> str | None:
    row = database.execute(
        "WITH RECURSIVE up(id, parent_id, session_id) AS (SELECT id, parent_id, session_id FROM "
        "tasks WHERE id=? UNION SELECT t.id, t.parent_id, t.session_id FROM tasks t JOIN up "
        "ON t.id=up.parent_id) SELECT session_id FROM up WHERE parent_id IS NULL",
        (task_id,),
    ).fetchone()
    return str(row[0]) if row else None


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"
