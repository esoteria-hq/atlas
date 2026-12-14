"""Shadow `observe` ("would-act") audit log for routines: records what would have run or been
filtered out without launching tasks, creating cards, or executing side effects."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal

from atlas.store.forgetting import Phase, Step

type ObserveDecision = Literal["would_run", "filtered_out", "cancelled_revision_changed"]

_VALID_DECISIONS = frozenset({"would_run", "filtered_out", "cancelled_revision_changed"})


@dataclass(frozen=True)
class ObserveRecord:
    routine_id: str
    revision: int
    occurrence: str
    source: str
    decision: ObserveDecision
    resource: str = ""
    reason: str = ""
    evidence_quote: str = ""


@dataclass(frozen=True)
class ObserveEntry:
    id: str
    routine_id: str
    revision: int
    occurrence: str
    source: str
    resource: str
    decision: ObserveDecision
    reason: str
    evidence_quote: str
    observed_at: float


def record(database: sqlite3.Connection, item: ObserveRecord, *, now: float) -> ObserveEntry | None:
    """In the caller's transaction: record one shadow-mode observation idempotently by
    `(routine_id, occurrence)`. Returns the inserted entry, or None if already recorded."""
    if item.decision not in _VALID_DECISIONS:
        raise ValueError(f"Unknown observe decision: {item.decision!r}")
    entry_id = uuid.uuid4().hex
    cursor = database.execute(
        "INSERT OR IGNORE INTO routine_observe_log "
        "(id,routine_id,revision,occurrence,source,resource,decision,reason,evidence_quote,"
        "observed_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            entry_id,
            item.routine_id,
            item.revision,
            item.occurrence,
            item.source,
            item.resource,
            item.decision,
            item.reason,
            item.evidence_quote,
            now,
        ),
    )
    if cursor.rowcount == 0:
        return None
    return ObserveEntry(
        id=entry_id,
        routine_id=item.routine_id,
        revision=item.revision,
        occurrence=item.occurrence,
        source=item.source,
        resource=item.resource,
        decision=item.decision,
        reason=item.reason,
        evidence_quote=item.evidence_quote,
        observed_at=now,
    )


def recorded_for_occurrence(database: sqlite3.Connection, routine_id: str, occurrence: str) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM routine_observe_log WHERE routine_id=? AND occurrence=?",
            (routine_id, occurrence),
        ).fetchone()
        is not None
    )


def list_for_routine(
    database: sqlite3.Connection, routine_id: str, *, limit: int = 50
) -> list[ObserveEntry]:
    rows = database.execute(
        "SELECT id,routine_id,revision,occurrence,source,resource,decision,reason,"
        "evidence_quote,observed_at FROM routine_observe_log "
        "WHERE routine_id=? ORDER BY observed_at DESC, rowid DESC LIMIT ?",
        (routine_id, limit),
    ).fetchall()
    return [ObserveEntry(*row) for row in rows]


def clear(database: sqlite3.Connection) -> None:
    database.execute("DELETE FROM routine_observe_log")


FORGETTING = (
    Step(
        "routine observe log",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: clear(forgetting.database),
    ),
)
