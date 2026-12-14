"""The user's spoken or typed draft revisions (`approval.revise`), kept for continual learning."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypedDict, Unpack, cast

from atlas.store.db import transaction

_COLUMNS = "id, card_id, card_kind, words, before_payload, after_payload, created_at, consumed_at"


class _RevisionParams(TypedDict):
    card_id: str
    card_kind: str
    words: str
    before_payload: Mapping[str, Any]
    after_payload: Mapping[str, Any]
    now: float


@dataclass(frozen=True)
class DraftRevision:
    id: str
    card_id: str
    card_kind: str
    words: str
    before_payload: dict[str, Any]
    after_payload: dict[str, Any]
    created_at: float
    consumed_at: float | None = None


def _row_to_revision(row: tuple[Any, ...]) -> DraftRevision:
    return DraftRevision(
        id=str(row[0]),
        card_id=str(row[1]),
        card_kind=str(row[2]),
        words=str(row[3]),
        before_payload=cast(dict[str, Any], json.loads(str(row[4]))),
        after_payload=cast(dict[str, Any], json.loads(str(row[5]))),
        created_at=float(row[6]),
        consumed_at=None if row[7] is None else float(row[7]),
    )


def record(database: sqlite3.Connection, **params: Unpack[_RevisionParams]) -> DraftRevision:
    """Persist one successful draft revision with its before and after editable fields."""
    cleaned = params["words"].strip()
    if not cleaned:
        raise ValueError("Revision words must not be empty.")
    revision_id = f"rev_{uuid.uuid4().hex[:12]}"
    before_copy = dict(params["before_payload"])
    after_copy = dict(params["after_payload"])
    card_id = params["card_id"]
    card_kind = params["card_kind"]
    now = params["now"]
    with transaction(database):
        database.execute(
            f"INSERT INTO draft_revisions ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                revision_id,
                card_id,
                card_kind,
                cleaned,
                json.dumps(before_copy, ensure_ascii=False),
                json.dumps(after_copy, ensure_ascii=False),
                now,
                None,
            ),
        )
    return DraftRevision(
        id=revision_id,
        card_id=card_id,
        card_kind=card_kind,
        words=cleaned,
        before_payload=before_copy,
        after_payload=after_copy,
        created_at=now,
        consumed_at=None,
    )


def unconsumed(database: sqlite3.Connection, *, limit: int = 20) -> list[DraftRevision]:
    """Newest-first draft revisions not yet consumed by the self-improvement loop."""
    if limit <= 0:
        return []
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM draft_revisions WHERE consumed_at IS NULL"
        " ORDER BY created_at DESC, rowid DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [_row_to_revision(row) for row in rows]


def recent(
    database: sqlite3.Connection,
    *,
    since: float | None = None,
    limit: int = 30,
) -> list[DraftRevision]:
    """Newest-first draft revisions, optionally bounded by `since` (inclusive)."""
    if limit <= 0:
        return []
    if since is None:
        rows = database.execute(
            f"SELECT {_COLUMNS} FROM draft_revisions ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    else:
        rows = database.execute(
            f"SELECT {_COLUMNS} FROM draft_revisions WHERE created_at >= ?"
            " ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (since, limit),
        ).fetchall()
    return [_row_to_revision(row) for row in rows]


def mark_consumed(database: sqlite3.Connection, ids: Sequence[str], *, now: float) -> int:
    """Mark the given unconsumed revision ids as consumed at `now`; returns rows updated."""
    unique_ids = list(dict.fromkeys(ids))
    if not unique_ids:
        return 0
    marks = ", ".join("?" for _ in unique_ids)
    with transaction(database):
        cursor = database.execute(
            f"UPDATE draft_revisions SET consumed_at = ?"
            f" WHERE id IN ({marks}) AND consumed_at IS NULL",
            (now, *unique_ids),
        )
    return int(cursor.rowcount)


def count_unconsumed(database: sqlite3.Connection) -> int:
    """Total draft revisions waiting to be consumed."""
    row = database.execute(
        "SELECT COUNT(*) FROM draft_revisions WHERE consumed_at IS NULL"
    ).fetchone()
    return 0 if row is None else int(row[0])
