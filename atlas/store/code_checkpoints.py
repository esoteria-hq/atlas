"""Turn-level workspace snapshots (`code_turn_checkpoints`) for 1-click undo in Atlas Code."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import cast

from atlas.store.db import transaction


@dataclass(frozen=True)
class CodeTurnCheckpoint:
    """One turn-level git tree snapshot recorded before an Atlas Code turn."""

    checkpoint_id: str
    session_id: str
    turn_index: int
    tree_sha: str
    label: str
    created_at: float


_COLUMNS = "checkpoint_id, session_id, turn_index, tree_sha, label, created_at"


def _row_to_checkpoint(row: tuple[object, ...]) -> CodeTurnCheckpoint:
    checkpoint_id, session_id, turn_index, tree_sha, label, created_at = row
    return CodeTurnCheckpoint(
        checkpoint_id=str(checkpoint_id),
        session_id=str(session_id),
        turn_index=int(cast(int, turn_index)),
        tree_sha=str(tree_sha),
        label=str(label) if label is not None else "",
        created_at=float(cast(float, created_at)),
    )


@dataclass(frozen=True)
class NewCheckpoint:
    """Snapshot fields needed to record a new turn checkpoint."""

    turn_index: int
    tree_sha: str
    label: str = ""


def record(
    connection: sqlite3.Connection,
    session_id: str,
    spec: NewCheckpoint,
    *,
    now: float,
) -> CodeTurnCheckpoint:
    """Insert and return a new turn checkpoint for `session_id`."""
    checkpoint = CodeTurnCheckpoint(
        checkpoint_id=uuid.uuid4().hex,
        session_id=session_id,
        turn_index=spec.turn_index,
        tree_sha=spec.tree_sha,
        label=spec.label,
        created_at=now,
    )
    with transaction(connection):
        connection.execute(
            f"INSERT INTO code_turn_checkpoints ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?)",
            (
                checkpoint.checkpoint_id,
                checkpoint.session_id,
                checkpoint.turn_index,
                checkpoint.tree_sha,
                checkpoint.label,
                checkpoint.created_at,
            ),
        )
    return checkpoint


def list_for_session(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    limit: int = 30,
) -> list[CodeTurnCheckpoint]:
    """Return turn checkpoints for `session_id`, newest first."""
    rows = connection.execute(
        f"""
        SELECT {_COLUMNS} FROM code_turn_checkpoints
        WHERE session_id = ?
        ORDER BY created_at DESC, turn_index DESC, checkpoint_id DESC
        LIMIT ?
        """,
        (session_id, max(0, limit)),
    ).fetchall()
    return [_row_to_checkpoint(row) for row in rows]


def get(
    connection: sqlite3.Connection,
    session_id: str,
    checkpoint_id: str,
) -> CodeTurnCheckpoint | None:
    """Return one turn checkpoint scoped to `session_id`, or None."""
    row = connection.execute(
        f"""
        SELECT {_COLUMNS} FROM code_turn_checkpoints
        WHERE session_id = ? AND checkpoint_id = ?
        """,
        (session_id, checkpoint_id),
    ).fetchone()
    return _row_to_checkpoint(row) if row is not None else None


def next_turn_index(connection: sqlite3.Connection, session_id: str) -> int:
    """Return the next 1-based turn index for `session_id`."""
    row = connection.execute(
        "SELECT COALESCE(MAX(turn_index), 0) + 1 FROM code_turn_checkpoints WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    return int(cast(int, row[0])) if row is not None else 1
