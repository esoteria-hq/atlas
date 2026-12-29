"""Watertight open-item invariants: evidence-grounded closing, orphan-active protection,
multi-step progress, attempt logging, and stuck or overdue escalation."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Required, TypedDict, Unpack, cast

from atlas.store import execution_cards, open_items
from atlas.store.db import transaction
from atlas.store.lifecycles import ROUTINE_AUTOMATION, TASKS

type StepStatus = Literal["open", "done", "blocked"]
type AttemptOutcome = Literal["progressed", "no_progress", "blocked", "failed"]

STUCK_CHECK_THRESHOLD = 3
_DEFAULT_HEAL_DELAY = 86_400.0
_REARM_FALLBACK_REASON = "the last check left no reason to look again"
_PASSIVE_SOURCES = frozenset(
    {
        "file",
        "rolodex",
        "glance",
        "atlas.round",
        "connection.ready",
        "connection.discovery",
        "atlas.check",
    }
)
_MAX_STEPS = 30
_MAX_STEP_TITLE = 300
_MAX_STEP_NOTE = 500
_MAX_ATTEMPT_SUMMARY = 500
_MAX_ATTEMPT_EVIDENCE = 2000
_STEP_STATUSES = frozenset({"open", "done", "blocked"})
_ATTEMPT_OUTCOMES = frozenset({"progressed", "no_progress", "blocked", "failed"})

_DRAFT_ONLY = re.compile(
    r"\b(?:"
    r"drafted(?:\s+\w+){0,2}\s+(?:reply|email|message|response|note|follow[- ]?up)"
    r"|left\s+a\s+draft"
    r"|saved\s+(?:a\s+)?draft"
    r"|wrote\s+a\s+draft"
    r"|prepared\s+(?:a\s+)?draft"
    r"|created\s+(?:a\s+)?draft"
    r"|draft\s+(?:is\s+)?(?:ready|saved|waiting|queued|created)"
    r")\b",
    re.IGNORECASE,
)
_SPECULATIVE = re.compile(
    r"\b(?:"
    r"will\s+check\s+later"
    r"|check\s+later"
    r"|assumed\s+done"
    r"|assuming\s+(?:it(?:'s|\s+is)\s+)?done"
    r"|probably\s+(?:done|signed|paid|merged|resolved|handled|complete|completed|finished)"
    r"|should\s+be\s+(?:done|resolved|finished|complete|completed)"
    r"|likely\s+(?:done|resolved|finished|complete|completed)"
    r"|looks\s+(?:like\s+it(?:'s|\s+is)\s+)?(?:done|resolved|finished)"
    r"|seems\s+(?:done|resolved|finished)"
    r"|might\s+be\s+done"
    r"|maybe\s+done"
    r"|must\s+be\s+done"
    r"|no\s+news\s+yet"
    r"|nothing\s+heard"
    r")\b",
    re.IGNORECASE,
)
_BARE_FILLER = frozenset(
    {
        "done",
        "ok",
        "okay",
        "yes",
        "yep",
        "completed",
        "complete",
        "finished",
        "resolved",
        "closed",
        "fixed",
        "all good",
        "all set",
        "looks good",
        "n/a",
    }
)
_STEP_MARKS: dict[str, str] = {"done": "[x]", "open": "[ ]", "blocked": "[!]"}


@dataclass(frozen=True)
class Step:
    item_id: str
    step_id: str
    position: int
    title: str
    status: StepStatus
    note: str
    updated_at: float


@dataclass(frozen=True)
class Attempt:
    id: int
    item_id: str
    summary: str
    outcome: AttemptOutcome
    evidence: str
    task_id: str
    created_at: float


@dataclass(frozen=True)
class WatchHealth:
    item_id: str
    checks_without_progress: int
    last_progress_at: float | None
    last_checked_at: float | None
    escalated_at: float | None
    escalation_reason: str


@dataclass(frozen=True)
class Escalation:
    item_id: str
    text: str
    reasons: tuple[str, ...]
    checks_without_progress: int
    deadline: float | None


class _CloseGateOptions(TypedDict, total=False):
    evidence: Required[str]
    source_refs: Required[Sequence[Mapping[str, Any]]]
    user_confirmed: bool
    user_directed: bool


_SENT_OR_CONFIRMED = re.compile(
    r"\b(?:sent|delivered|approved|confirmed|received|paid|signed|merged|cleared|completed)\b",
    re.IGNORECASE,
)


def _evidence_problem(cleaned: str, *, user_confirmed: bool) -> str | None:
    if not cleaned:
        return (
            "Cannot close as done without evidence: cite a grounded source or card outcome, "
            "or pass user_confirmed=true after the user confirms completion."
        )
    if user_confirmed:
        return None
    if _DRAFT_ONLY.search(cleaned) and not _SENT_OR_CONFIRMED.search(cleaned):
        return (
            "Cannot close as done on draft-only work: saving or preparing a draft does not "
            "complete the outcome. Keep it open until the reply is sent and verified, or pass "
            "user_confirmed=true if the user confirmed it is done."
        )
    if _SPECULATIVE.search(cleaned):
        return (
            "Cannot close as done on speculative evidence: verify the real source first, "
            "or pass user_confirmed=true after the user confirms completion."
        )
    normalized = re.sub(r"[.!?\s]+$", "", cleaned.lower()).strip()
    if normalized in _BARE_FILLER:
        return (
            "Cannot close as done with bare ungrounded evidence: explain what verified "
            "completion and cite a source, settled card outcome, or pass user_confirmed=true."
        )
    return None


def close_gate_problem(
    database: sqlite3.Connection,
    item: open_items.Item,
    **options: Unpack[_CloseGateOptions],
) -> str | None:
    """Refusal reason when closing `item` as done lacks verified grounding; None when allowed."""
    evidence = options["evidence"]
    source_refs = options["source_refs"]
    user_confirmed = options.get("user_confirmed", False)
    user_directed = options.get("user_directed", False)
    problem = _evidence_problem(evidence.strip(), user_confirmed=user_confirmed)
    if problem is not None:
        return problem
    if (
        user_confirmed
        or source_refs
        or _has_settled_card_outcome(database, item.id)
        or user_directed
    ):
        return None
    return (
        "Cannot close as done without verified grounding: attach grounded source_refs with "
        "concrete evidence, settle a linked card outcome, or set user_confirmed=true."
    )


def _has_settled_card_outcome(database: sqlite3.Connection, item_id: str) -> bool:
    row = database.execute(
        "SELECT 1 FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
        "WHERE c.open_item_id=? "
        "AND NOT EXISTS ("
        "SELECT 1 FROM approvals a WHERE a.session_id=t.session_id AND a.status='pending'"
        ") "
        "AND t.status='completed' LIMIT 1",
        (item_id,),
    ).fetchone()
    return row is not None


def _has_active_routine(database: sqlite3.Connection, item_id: str) -> bool:
    row = database.execute(
        "SELECT 1 FROM open_item_routines l "
        "JOIN routine_automation a ON a.routine_id=l.routine_id "
        "WHERE l.item_id=? AND l.stopped_at IS NULL "
        f"AND a.state IN {ROUTINE_AUTOMATION.sql('live')} LIMIT 1",
        (item_id,),
    ).fetchone()
    return row is not None


def _has_active_work_card(database: sqlite3.Connection, item_id: str, now: float) -> bool:
    if execution_cards.live_cards(database, item_id, now=now):
        return True
    row = database.execute(
        "SELECT 1 FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
        f"WHERE c.open_item_id=? AND t.status IN {TASKS.sql('unfinished')} LIMIT 1",
        (item_id,),
    ).fetchone()
    return row is not None


def _has_event_source_refs(refs: object) -> bool:
    if not isinstance(refs, list):
        return False
    for entry in cast(list[object], refs):
        if isinstance(entry, dict):
            source = cast(dict[str, object], entry).get("source")
            if isinstance(source, str) and source and source not in _PASSIVE_SOURCES:
                return True
    return False


def _has_event_source(item: open_items.Item) -> bool:
    return _has_event_source_refs(json.loads(item.sources_json or "[]"))


def orphan_clear_problem(
    database: sqlite3.Connection,
    before: open_items.Item,
    candidate: Mapping[str, Any],
    *,
    now: float,
) -> str | None:
    """Refusal reason when an edit clears `check_at` on an active open item with no live card,
    active routine, or event-capable source; None when the transition is safe."""
    clearing_active = (
        before.status == "open"
        and candidate.get("status", "open") == "open"
        and before.monitoring == "active"
        and candidate.get("monitoring", before.monitoring) == "active"
        and before.check_at is not None
        and candidate.get("check_at") is None
    )
    if not clearing_active:
        return None
    if _has_event_source_refs(candidate.get("source_refs")) or _has_event_source(before):
        return None
    if _has_active_work_card(database, before.id, now) or _has_active_routine(database, before.id):
        return None
    return (
        "Cannot clear Next check (check_at) on an actively monitored open item with no live card "
        "or active routine: keep a future Next check time, or set Tracking to paused/stopped "
        "with a reason."
    )


def find_orphans(database: sqlite3.Connection, now: float) -> list[open_items.Item]:
    """Open, actively monitored items with no `check_at`, no event-capable source, no live card,
    and no active routine."""
    orphans: list[open_items.Item] = []
    for item in open_items.open_now(database):
        if item.monitoring != "active" or item.check_at is not None:
            continue
        if _has_event_source(item):
            continue
        if execution_cards.live_cards(database, item.id, now=now):
            continue
        if _has_active_routine(database, item.id):
            continue
        orphans.append(item)
    return orphans


def _heal_target(
    database: sqlite3.Connection, item: open_items.Item, now: float, default_delay: float
) -> float | None:
    row = database.execute("SELECT check_ends_at FROM open_items WHERE id=?", (item.id,)).fetchone()
    ends_at = float(row[0]) if row and row[0] is not None else None
    if ends_at is not None and ends_at <= now:
        return None
    target = now + default_delay
    if item.deadline is not None and now < item.deadline < target:
        target = max(now + 60.0, item.deadline - 1800.0)
    if ends_at is not None and target >= ends_at:
        target = now + (ends_at - now) / 2.0
    return target


def heal_orphans(
    database: sqlite3.Connection,
    now: float,
    *,
    grace_seconds: float = _DEFAULT_HEAL_DELAY,
    default_delay: float = _DEFAULT_HEAL_DELAY,
) -> list[str]:
    """Schedule a default Next check for active orphan items untouched for `grace_seconds`."""
    healed: list[str] = []
    orphans = [
        item for item in find_orphans(database, now) if now - item.updated_at >= grace_seconds
    ]
    if not orphans:
        return healed
    for item in orphans:
        target = _heal_target(database, item, now, default_delay)
        if target is None:
            continue
        reason = (
            "automatic follow-up for active open item"
            if not item.check_reason or item.check_reason == _REARM_FALLBACK_REASON
            else item.check_reason
        )
        try:
            open_items.change(
                database,
                item.id,
                item.revision,
                {"check_at": target, "check_reason": reason},
                evidence="Scheduled default follow-up check so active item does not drift.",
                task_id="",
                now=now,
            )
        except ValueError:
            continue
        healed.append(item.id)
    return healed


def replace_steps(
    database: sqlite3.Connection,
    item_id: str,
    steps_input: object,
    *,
    now: float,
) -> list[Step]:
    """Validate and replace the ordered checklist steps for `item_id`."""
    parsed = _parse_steps(steps_input)
    with transaction(database):
        database.execute("DELETE FROM open_item_steps WHERE item_id=?", (item_id,))
        for position, (step_id, title, status, note) in enumerate(parsed):
            database.execute(
                "INSERT INTO open_item_steps"
                "(item_id,step_id,position,title,status,note,updated_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (item_id, step_id, position, title, status, note, now),
            )
    return steps_of(database, item_id)


def _parse_steps(steps_input: object) -> list[tuple[str, str, StepStatus, str]]:
    if not isinstance(steps_input, list):
        raise ValueError("Provide steps as a list of step objects.")
    raw_list = cast(list[object], steps_input)
    if len(raw_list) > _MAX_STEPS:
        raise ValueError(f"Provide at most {_MAX_STEPS} steps per open item.")
    result: list[tuple[str, str, StepStatus, str]] = []
    seen_ids: set[str] = set()
    for idx, entry in enumerate(raw_list):
        if not isinstance(entry, dict):
            raise ValueError("Each step must be an object with title and optional status and note.")
        raw = cast(dict[str, object], entry)
        title = raw.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > _MAX_STEP_TITLE:
            raise ValueError(
                f"Each step needs a nonempty title of at most {_MAX_STEP_TITLE} characters."
            )
        status = raw.get("status", "open")
        if not isinstance(status, str) or status not in _STEP_STATUSES:
            raise ValueError("Step status must be open, done, or blocked.")
        note = raw.get("note", "")
        if not isinstance(note, str) or len(note) > _MAX_STEP_NOTE:
            raise ValueError(f"Step note must be text of at most {_MAX_STEP_NOTE} characters.")
        step_id = _unique_step_id(raw.get("step_id"), idx, seen_ids)
        seen_ids.add(step_id)
        result.append((step_id, title.strip(), cast(StepStatus, status), note.strip()))
    return result


def _unique_step_id(raw_id: object, idx: int, seen_ids: set[str]) -> str:
    candidate = raw_id.strip() if isinstance(raw_id, str) else ""
    if candidate and len(candidate) <= 80 and candidate not in seen_ids:
        return candidate
    number = idx + 1
    while (fallback := f"step-{number}") in seen_ids:
        number += 1
    return fallback


def steps_of(database: sqlite3.Connection, item_id: str) -> list[Step]:
    """Every structured step for `item_id`, in checklist order."""
    rows = database.execute(
        "SELECT item_id,step_id,position,title,status,note,updated_at "
        "FROM open_item_steps WHERE item_id=? ORDER BY position,step_id",
        (item_id,),
    ).fetchall()
    return [
        Step(
            item_id=str(row[0]),
            step_id=str(row[1]),
            position=int(row[2]),
            title=str(row[3]),
            status=cast(StepStatus, str(row[4])),
            note=str(row[5]),
            updated_at=float(row[6]),
        )
        for row in rows
    ]


class _RecordAttemptOptions(TypedDict, total=False):
    summary: Required[str]
    outcome: Required[str]
    evidence: str
    task_id: str
    now: Required[float]


def record_attempt(
    database: sqlite3.Connection,
    item_id: str,
    **options: Unpack[_RecordAttemptOptions],
) -> Attempt:
    """Append one check/progress attempt and update `open_item_watch_health`."""
    summary = options["summary"]
    outcome = options["outcome"]
    evidence = options.get("evidence", "")
    task_id = options.get("task_id", "")
    now = options["now"]
    if not summary.strip() or len(summary) > _MAX_ATTEMPT_SUMMARY:
        raise ValueError(
            f"Provide a nonempty attempt summary of at most {_MAX_ATTEMPT_SUMMARY} characters."
        )
    if outcome not in _ATTEMPT_OUTCOMES:
        raise ValueError("Attempt outcome must be progressed, no_progress, blocked, or failed.")
    if len(evidence) > _MAX_ATTEMPT_EVIDENCE:
        raise ValueError(
            f"Provide attempt evidence as text of at most {_MAX_ATTEMPT_EVIDENCE} characters."
        )
    clean_summary = summary.strip()
    clean_evidence = evidence.strip()
    with transaction(database):
        cursor = database.execute(
            "INSERT INTO open_item_attempts"
            "(item_id,summary,outcome,evidence,task_id,created_at) VALUES(?,?,?,?,?,?)",
            (item_id, clean_summary, outcome, clean_evidence, task_id, now),
        )
        attempt_id = int(cursor.lastrowid or 0)
        _update_health(database, item_id, cast(AttemptOutcome, outcome), now)
    return Attempt(
        id=attempt_id,
        item_id=item_id,
        summary=clean_summary,
        outcome=cast(AttemptOutcome, outcome),
        evidence=clean_evidence,
        task_id=task_id,
        created_at=now,
    )


def _update_health(
    database: sqlite3.Connection, item_id: str, outcome: AttemptOutcome, now: float
) -> None:
    row = database.execute(
        "SELECT checks_without_progress,last_progress_at,escalated_at,escalation_reason "
        "FROM open_item_watch_health WHERE item_id=?",
        (item_id,),
    ).fetchone()
    if outcome == "progressed":
        database.execute(
            "INSERT INTO open_item_watch_health"
            "(item_id,checks_without_progress,last_progress_at,last_checked_at,"
            "escalated_at,escalation_reason) VALUES(?,0,?,?,NULL,'') "
            "ON CONFLICT(item_id) DO UPDATE SET "
            "checks_without_progress=0,last_progress_at=excluded.last_progress_at,"
            "last_checked_at=excluded.last_checked_at,escalated_at=NULL,escalation_reason=''",
            (item_id, now, now),
        )
        from atlas.store import open_item_stuck

        open_item_stuck.release_for_item(database, item_id)
        return
    prev_checks = int(row[0]) if row else 0
    last_progress = float(row[1]) if row and row[1] is not None else None
    escalated_at = float(row[2]) if row and row[2] is not None else None
    reason = str(row[3]) if row else ""
    if outcome == "failed":
        database.execute(
            "INSERT INTO open_item_watch_health"
            "(item_id,checks_without_progress,last_progress_at,last_checked_at,"
            "escalated_at,escalation_reason) VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(item_id) DO UPDATE SET last_checked_at=excluded.last_checked_at",
            (item_id, prev_checks, last_progress, now, escalated_at, reason),
        )
        return
    new_checks = prev_checks + 1
    if new_checks >= STUCK_CHECK_THRESHOLD:
        escalated_at = escalated_at or now
        reason = f"stuck ({new_checks} checks without progress)"
    database.execute(
        "INSERT INTO open_item_watch_health"
        "(item_id,checks_without_progress,last_progress_at,last_checked_at,"
        "escalated_at,escalation_reason) VALUES(?,?,?,?,?,?) "
        "ON CONFLICT(item_id) DO UPDATE SET "
        "checks_without_progress=excluded.checks_without_progress,"
        "last_checked_at=excluded.last_checked_at,"
        "escalated_at=excluded.escalated_at,"
        "escalation_reason=excluded.escalation_reason",
        (item_id, new_checks, last_progress, now, escalated_at, reason),
    )


def attempts_of(database: sqlite3.Connection, item_id: str, *, limit: int = 5) -> list[Attempt]:
    """Most recent attempts for `item_id`, newest first."""
    rows = database.execute(
        "SELECT id,item_id,summary,outcome,evidence,task_id,created_at "
        "FROM open_item_attempts WHERE item_id=? ORDER BY created_at DESC,id DESC LIMIT ?",
        (item_id, limit),
    ).fetchall()
    return [
        Attempt(
            id=int(row[0]),
            item_id=str(row[1]),
            summary=str(row[2]),
            outcome=cast(AttemptOutcome, str(row[3])),
            evidence=str(row[4]),
            task_id=str(row[5]),
            created_at=float(row[6]),
        )
        for row in rows
    ]


def health_of(database: sqlite3.Connection, item_id: str) -> WatchHealth | None:
    """Stored watch health row for `item_id`, or None when no attempts or escalations exist."""
    row = database.execute(
        "SELECT item_id,checks_without_progress,last_progress_at,last_checked_at,"
        "escalated_at,escalation_reason FROM open_item_watch_health WHERE item_id=?",
        (item_id,),
    ).fetchone()
    if row is None:
        return None
    return WatchHealth(
        item_id=str(row[0]),
        checks_without_progress=int(row[1]),
        last_progress_at=float(row[2]) if row[2] is not None else None,
        last_checked_at=float(row[3]) if row[3] is not None else None,
        escalated_at=float(row[4]) if row[4] is not None else None,
        escalation_reason=str(row[5]),
    )


def escalations_due(database: sqlite3.Connection, now: float) -> list[Escalation]:
    """Open items that are stuck (`checks_without_progress >= STUCK_CHECK_THRESHOLD`) or overdue
    (`deadline < now`)."""
    found: list[Escalation] = []
    for item in open_items.open_now(database):
        health = health_of(database, item.id)
        checks = health.checks_without_progress if health else 0
        reasons: list[str] = []
        if checks >= STUCK_CHECK_THRESHOLD:
            reasons.append(f"stuck ({checks} checks without progress)")
        if item.deadline is not None and item.deadline < now:
            reasons.append("overdue (deadline passed)")
        if reasons:
            found.append(
                Escalation(
                    item_id=item.id,
                    text=item.text,
                    reasons=tuple(reasons),
                    checks_without_progress=checks,
                    deadline=item.deadline,
                )
            )
    return found


def mark_escalations(database: sqlite3.Connection, now: float) -> list[Escalation]:
    """Record escalation timestamps and reasons in `open_item_watch_health` for due items, and
    clear stale escalations for items no longer due."""
    due = escalations_due(database, now)
    due_ids = {esc.item_id for esc in due}
    with transaction(database):
        if due_ids:
            marks = ",".join("?" * len(due_ids))
            database.execute(
                "UPDATE open_item_watch_health SET escalated_at=NULL,escalation_reason='' "
                f"WHERE escalated_at IS NOT NULL AND item_id NOT IN ({marks})",
                tuple(sorted(due_ids)),
            )
        else:
            database.execute(
                "UPDATE open_item_watch_health SET escalated_at=NULL,escalation_reason='' "
                "WHERE escalated_at IS NOT NULL"
            )
        for esc in due:
            reason = "; ".join(esc.reasons)
            database.execute(
                "INSERT INTO open_item_watch_health"
                "(item_id,checks_without_progress,last_checked_at,escalated_at,escalation_reason) "
                "VALUES(?,?,?,?,?) "
                "ON CONFLICT(item_id) DO UPDATE SET "
                "escalated_at=COALESCE(open_item_watch_health.escalated_at, excluded.escalated_at),"
                "escalation_reason=excluded.escalation_reason",
                (esc.item_id, esc.checks_without_progress, now, now, reason),
            )
    return due


def steps_line(database: sqlite3.Connection, item_id: str) -> str:
    """Concise single-line checklist rendering, or '' when `item_id` has no steps."""
    return format_steps(steps_of(database, item_id))


def format_steps(steps: Sequence[Step]) -> str:
    if not steps:
        return ""
    parts = [
        f"{_STEP_MARKS.get(step.status, '[ ]')} {step.title}"
        + (f" ({step.note})" if step.note else "")
        for step in steps
    ]
    return "; ".join(parts)


def attempts_line(
    database: sqlite3.Connection, item_id: str, fmt_when: Callable[[float], str]
) -> str:
    """Concise single-line summary of the most recent attempts, or '' when none exist."""
    return format_attempts(attempts_of(database, item_id, limit=3), fmt_when)


def format_attempts(recent: Sequence[Attempt], fmt_when: Callable[[float], str]) -> str:
    if not recent:
        return ""
    return "; ".join(
        f"{fmt_when(attempt.created_at)} [{attempt.outcome}] {attempt.summary}"
        for attempt in recent
    )


def attention_line(
    database: sqlite3.Connection,
    item_id: str,
    *,
    deadline: float | None,
    now: float | None,
    fmt_when: Callable[[float], str],
) -> str:
    """Escalation warning line for stuck or overdue open items, or '' for healthy items."""
    return format_attention(
        health_of(database, item_id), deadline=deadline, now=now, fmt_when=fmt_when
    )


def format_attention(
    health: WatchHealth | None,
    *,
    deadline: float | None,
    now: float | None,
    fmt_when: Callable[[float], str],
) -> str:
    parts: list[str] = []
    if health and health.checks_without_progress >= STUCK_CHECK_THRESHOLD:
        parts.append(f"stuck ({health.checks_without_progress} checks without progress)")
    if deadline is not None and now is not None and deadline < now:
        parts.append(f"overdue (deadline {fmt_when(deadline)})")
    elif (
        not parts
        and health
        and health.escalated_at is not None
        and health.escalation_reason
        and (
            "overdue" not in health.escalation_reason
            or (deadline is not None and (now is None or deadline < now))
        )
    ):
        parts.append(health.escalation_reason)
    return "; ".join(parts)


@dataclass(frozen=True)
class BulkHealth:
    steps: dict[str, list[Step]]
    attempts: dict[str, list[Attempt]]
    health: dict[str, WatchHealth]


def load_all(database: sqlite3.Connection) -> BulkHealth:
    """Every item's steps, newest 3 attempts and watch health in three queries."""
    steps: dict[str, list[Step]] = {}
    for row in database.execute(
        "SELECT item_id,step_id,position,title,status,note,updated_at "
        "FROM open_item_steps ORDER BY item_id,position,step_id"
    ):
        item_id = str(row[0])
        steps.setdefault(item_id, []).append(
            Step(
                item_id=item_id,
                step_id=str(row[1]),
                position=int(row[2]),
                title=str(row[3]),
                status=cast(StepStatus, str(row[4])),
                note=str(row[5]),
                updated_at=float(row[6]),
            )
        )
    attempts: dict[str, list[Attempt]] = {}
    for row in database.execute(
        "SELECT id,item_id,summary,outcome,evidence,task_id,created_at "
        "FROM open_item_attempts ORDER BY created_at DESC,id DESC"
    ):
        item_id = str(row[1])
        bucket = attempts.setdefault(item_id, [])
        if len(bucket) < 3:
            bucket.append(
                Attempt(
                    id=int(row[0]),
                    item_id=item_id,
                    summary=str(row[2]),
                    outcome=cast(AttemptOutcome, str(row[3])),
                    evidence=str(row[4]),
                    task_id=str(row[5]),
                    created_at=float(row[6]),
                )
            )
    health: dict[str, WatchHealth] = {}
    for row in database.execute(
        "SELECT item_id,checks_without_progress,last_progress_at,last_checked_at,"
        "escalated_at,escalation_reason FROM open_item_watch_health"
    ):
        item_id = str(row[0])
        health[item_id] = WatchHealth(
            item_id=item_id,
            checks_without_progress=int(row[1]),
            last_progress_at=float(row[2]) if row[2] is not None else None,
            last_checked_at=float(row[3]) if row[3] is not None else None,
            escalated_at=float(row[4]) if row[4] is not None else None,
            escalation_reason=str(row[5]),
        )
    return BulkHealth(steps, attempts, health)
