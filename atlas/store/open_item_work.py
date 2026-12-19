"""The runs that worked on an Open item, newest first, as its block's Work so far line names
them."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from atlas import card_kinds
from atlas.store import run_kind
from atlas.store.lifecycles import TASKS

MOST = 3

# What kind of run each was, in the project's words.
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
_STATUSES = {
    "waiting": "waiting",
    "completed": "finished",
    "failed": "failed",
    "stopped": "stopped",
}
_DRAFTS = tuple(sorted(card_kinds.in_family("draft")))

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
    runs: tuple[Run, ...]
    older: int

    def line(self, when: Callable[[float], str]) -> str:
        entries = [run.entry(when) for run in self.runs]
        if self.older:
            entries.append(f"{self.older} older left out")
        return "; ".join(entries) or "none"


def of(database: sqlite3.Connection, item_id: str, *, reader: str | None = None) -> WorkSoFar:
    """The item's runs as its Work so far line names them, one per session, without the session
    of the task `reader`'s root."""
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
    if status == "waiting" and any(kind in _DRAFTS for kind in waiting):
        return "draft waiting"
    if status == "waiting" and any(waiting):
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


_ALL_TOUCHED = """
SELECT item_id, task_id FROM open_item_history WHERE task_id IS NOT NULL
UNION SELECT id, origin_task_id FROM open_items WHERE origin_task_id IS NOT NULL
UNION SELECT open_item_id, task_id FROM execution_cards WHERE open_item_id IS NOT NULL
UNION SELECT c.open_item_id, f.task_id FROM execution_followups f
  JOIN execution_cards c ON c.task_id=f.execution_id WHERE c.open_item_id IS NOT NULL
UNION SELECT k.item_id, r.task_id FROM routine_runs r
  JOIN open_item_checks k ON k.routine_id=r.routine_id WHERE r.task_id IS NOT NULL
"""


def _chunked(values: list[str], size: int = 500) -> list[list[str]]:
    return [values[start : start + size] for start in range(0, len(values), size)]


def _root_map(
    task_info: dict[str, tuple[str | None, str, str, str | None, str, float, bool]],
) -> tuple[dict[str, str], dict[str, set[str]], dict[str, set[str]]]:
    root_of: dict[str, str] = {}
    for tid in task_info:
        if tid in root_of:
            continue
        trail: list[str] = []
        seen: set[str] = set()
        current = tid
        while current not in root_of and current in task_info and current not in seen:
            seen.add(current)
            trail.append(current)
            parent = task_info[current][0]
            if parent is None or parent not in task_info:
                break
            current = parent
        top = root_of.get(current, current)
        for member in trail:
            root_of[member] = top
    family_tasks: dict[str, set[str]] = {}
    family_sessions: dict[str, set[str]] = {}
    for tid, info in task_info.items():
        top = root_of[tid]
        family_tasks.setdefault(top, set()).add(tid)
        family_sessions.setdefault(top, set()).add(info[1])
    return root_of, family_tasks, family_sessions


def _batch_run_details(
    database: sqlite3.Connection,
    roots: list[str],
    family_tasks: dict[str, set[str]],
    family_sessions: dict[str, set[str]],
) -> tuple[dict[str, int], dict[str, int], dict[str, list[str]], dict[str, str]]:
    all_tids = sorted({tid for root in roots for tid in family_tasks.get(root, ())})
    all_sids = sorted({sid for root in roots for sid in family_sessions.get(root, ())})
    files_by_task: dict[str, int] = {}
    for chunk in _chunked(all_tids):
        marks = ",".join("?" * len(chunk))
        for tid, count in database.execute(
            f"SELECT task_id, count(*) FROM published_files WHERE task_id IN ({marks}) "
            "GROUP BY task_id",
            chunk,
        ):
            files_by_task[str(tid)] = int(count)
    drafts_by_session: dict[str, int] = {}
    waiting_by_session: dict[str, list[str]] = {}
    for chunk in _chunked(all_sids):
        marks = ",".join("?" * len(chunk))
        for sid, count in database.execute(
            f"SELECT session_id, count(*) FROM saved_drafts WHERE session_id IN ({marks}) "
            "GROUP BY session_id",
            chunk,
        ):
            drafts_by_session[str(sid)] = int(count)
        for sid, kind in database.execute(
            f"SELECT session_id, kind FROM approvals WHERE status='pending' "
            f"AND session_id IN ({marks})",
            chunk,
        ):
            waiting_by_session.setdefault(str(sid), []).append(str(kind))
    outcomes_by_root: dict[str, str] = {}
    for chunk in _chunked(roots):
        marks = ",".join("?" * len(chunk))
        for tid, outcome in database.execute(
            f"SELECT task_id, outcome FROM runs WHERE outcome IS NOT NULL AND task_id IN ({marks}) "
            "ORDER BY started_at DESC, rowid DESC",
            chunk,
        ):
            outcomes_by_root.setdefault(str(tid), str(outcome))
    return files_by_task, drafts_by_session, waiting_by_session, outcomes_by_root


def _select_roots(
    touched: dict[str, list[str]],
    task_info: dict[str, tuple[str | None, str, str, str | None, str, float, bool]],
    root_of: dict[str, str],
    reader_session: str | None,
) -> tuple[dict[str, tuple[list[str], int]], set[str]]:
    selected: dict[str, tuple[list[str], int]] = {}
    needed_roots: set[str] = set()
    for item_id, tids in touched.items():
        roots = [
            rid
            for rid in {root_of[tid] for tid in tids if tid in root_of}
            if task_info[rid][0] is None and task_info[rid][6]
        ]
        roots.sort(key=lambda rid: (-task_info[rid][5], rid))
        seen: set[str | None] = {reader_session}
        deduped: list[str] = []
        for rid in roots:
            sid = task_info[rid][1]
            if sid not in seen:
                seen.add(sid)
                deduped.append(rid)
        top = deduped[:MOST]
        selected[item_id] = (top, max(0, len(deduped) - MOST))
        needed_roots.update(top)
    return selected, needed_roots


def _batch_ending(status: str, waiting: list[str], outcome: str | None) -> str:
    if status in TASKS.group("going"):
        return "still working"
    if status == "waiting" and any(k in _DRAFTS for k in waiting):
        return "draft waiting"
    if status == "waiting" and waiting:
        return "approval waiting"
    if outcome is not None:
        return _OUTCOMES.get(outcome, outcome)
    return _STATUSES.get(status, status)


def all_of(database: sqlite3.Connection, *, reader: str | None = None) -> dict[str, WorkSoFar]:
    """Every item's Work so far in O(1) queries, matching `of` per item."""
    touched: dict[str, list[str]] = {}
    for item_id, task_id in database.execute(_ALL_TOUCHED).fetchall():
        touched.setdefault(str(item_id), []).append(str(task_id))
    if not touched:
        return {}
    task_info: dict[str, tuple[str | None, str, str, str | None, str, float, bool]] = {
        str(row[0]): (
            row[1],
            str(row[2]),
            str(row[3]),
            row[4],
            str(row[5]),
            float(row[6]),
            bool(row[7]),
        )
        for row in database.execute(
            "SELECT t.id, t.parent_id, t.session_id, t.toolset, t.subagent_type, t.status, "
            "t.created_at, s.id IS NOT NULL FROM tasks t LEFT JOIN sessions s ON s.id=t.session_id"
        )
    }
    root_of, family_tasks, family_sessions = _root_map(task_info)
    reader_session = task_info[root_of[reader]][1] if reader and reader in root_of else None
    selected, needed_roots = _select_roots(touched, task_info, root_of, reader_session)
    if not needed_roots:
        return {item_id: WorkSoFar((), older) for item_id, (_, older) in selected.items()}
    files_by_task, drafts_by_session, waiting_by_session, outcomes_by_root = _batch_run_details(
        database, sorted(needed_roots), family_tasks, family_sessions
    )
    runs_by_root: dict[str, Run] = {}
    for rid in needed_roots:
        _, sid, toolset, subagent_type, status, created_at, _ = task_info[rid]
        kind = run_kind.kind_of(toolset, subagent_type).name
        files = sum(files_by_task.get(tid, 0) for tid in family_tasks.get(rid, ()))
        drafts = sum(drafts_by_session.get(s, 0) for s in family_sessions.get(rid, ()))
        waiting = [k for s in family_sessions.get(rid, ()) for k in waiting_by_session.get(s, ())]
        ending = _batch_ending(status, waiting, outcomes_by_root.get(rid))
        runs_by_root[rid] = Run(sid, _KINDS.get(kind, "run"), created_at, ending, files, drafts)
    return {
        item_id: WorkSoFar(tuple(runs_by_root[rid] for rid in top), older)
        for item_id, (top, older) in selected.items()
    }
