"""Structured attribution events and non-pick classification for Atlas's self-improvement spine."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Required, TypedDict, Unpack, cast

from atlas.store.db import transaction

NonPickReason = Literal[
    "never_seen",
    "seen_no_action",
    "dismissed_wrong_time",
    "dismissed_not_needed",
    "dismissed_already_handled",
    "dismissed_other",
    "user_acted_independently",
    "failed",
    "superseded",
]

type RefId = str | None

_COLUMNS = (
    "id, run_id, session_id, card_id, card_kind, surface, routine_id,"
    " skills_json, subagents_json, harness_entries_json,"
    " outcome, edit_ratio, edit_summary, non_pick_reason, created_at"
)

_ACTED_OR_ACTIVE: frozenset[str] = frozenset(
    {"acted as written", "acted after edits", "waiting", "set aside"}
)

_DISMISS_REASON_MAP: dict[str, NonPickReason] = {
    "wrong_time": "dismissed_wrong_time",
    "already_done": "dismissed_already_handled",
    "already_handled": "dismissed_already_handled",
    "not_needed": "dismissed_not_needed",
    "not_important": "dismissed_not_needed",
    "too_noisy": "dismissed_not_needed",
    "not_useful": "dismissed_not_needed",
}


class _AttributionParams(TypedDict, total=False):
    surface: Required[str]
    outcome: Required[str]
    now: Required[float]
    run_id: str | None
    session_id: str | None
    card_id: str | None
    card_kind: str | None
    routine_id: str | None
    skills: Sequence[str]
    subagents: Sequence[str]
    harness_entries: Sequence[str]
    edit_ratio: float | None
    edit_summary: str | None
    non_pick_reason: str | None


@dataclass(frozen=True)
class AttributionEvent:
    id: str
    run_id: RefId
    session_id: RefId
    card_id: RefId
    card_kind: str | None
    surface: str
    routine_id: RefId
    skills: tuple[str, ...]
    subagents: tuple[str, ...]
    harness_entries: tuple[str, ...]
    outcome: str
    edit_ratio: float | None
    edit_summary: str | None
    non_pick_reason: str | None
    created_at: float


def _decode_str_tuple(raw: Any) -> tuple[str, ...]:
    items = cast(list[object], json.loads(str(raw)))
    return tuple(str(item) for item in items)


def _row_to_event(row: tuple[Any, ...]) -> AttributionEvent:
    return AttributionEvent(
        id=str(row[0]),
        run_id=None if row[1] is None else str(row[1]),
        session_id=None if row[2] is None else str(row[2]),
        card_id=None if row[3] is None else str(row[3]),
        card_kind=None if row[4] is None else str(row[4]),
        surface=str(row[5]),
        routine_id=None if row[6] is None else str(row[6]),
        skills=_decode_str_tuple(row[7]),
        subagents=_decode_str_tuple(row[8]),
        harness_entries=_decode_str_tuple(row[9]),
        outcome=str(row[10]),
        edit_ratio=None if row[11] is None else float(row[11]),
        edit_summary=None if row[12] is None else str(row[12]),
        non_pick_reason=None if row[13] is None else str(row[13]),
        created_at=float(row[14]),
    )


def classify_non_pick(
    *,
    seen_at: float | None,
    fate: str,
    dismiss_reason: str | None = None,
    user_wrote_while_open: bool = False,
) -> NonPickReason | None:
    """Classify why a card was not picked up, or None if acted on or still active."""
    if fate in _ACTED_OR_ACTIVE:
        return None
    if user_wrote_while_open or fate in ("you handled it", "handled elsewhere"):
        return "user_acted_independently"
    if fate == "failed":
        return "failed"
    if fate == "dismissed":
        return _DISMISS_REASON_MAP.get(dismiss_reason or "", "dismissed_other")
    if fate in ("expired", "left", "never seen", "seen and left"):
        unseen = fate == "never seen" or (fate != "seen and left" and seen_at is None)
        return "never_seen" if unseen else "seen_no_action"
    return "superseded"


def record(database: sqlite3.Connection, **params: Unpack[_AttributionParams]) -> AttributionEvent:
    """Persist one attribution event linking work surfaces, skills, and outcomes."""
    event = AttributionEvent(
        id=f"attr_{uuid.uuid4().hex[:12]}",
        run_id=params.get("run_id"),
        session_id=params.get("session_id"),
        card_id=params.get("card_id"),
        card_kind=params.get("card_kind"),
        surface=params["surface"],
        routine_id=params.get("routine_id"),
        skills=tuple(params.get("skills", ())),
        subagents=tuple(params.get("subagents", ())),
        harness_entries=tuple(params.get("harness_entries", ())),
        outcome=params["outcome"],
        edit_ratio=params.get("edit_ratio"),
        edit_summary=params.get("edit_summary"),
        non_pick_reason=params.get("non_pick_reason"),
        created_at=params["now"],
    )
    with transaction(database):
        _insert(database, event)
    return event


def _insert(database: sqlite3.Connection, event: AttributionEvent) -> None:
    database.execute(
        f"INSERT INTO attribution_events ({_COLUMNS})"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            event.id,
            event.run_id,
            event.session_id,
            event.card_id,
            event.card_kind,
            event.surface,
            event.routine_id,
            json.dumps(list(event.skills), ensure_ascii=False),
            json.dumps(list(event.subagents), ensure_ascii=False),
            json.dumps(list(event.harness_entries), ensure_ascii=False),
            event.outcome,
            event.edit_ratio,
            event.edit_summary,
            event.non_pick_reason,
            event.created_at,
        ),
    )


def recent(
    database: sqlite3.Connection,
    *,
    since: float | None = None,
    surface: str | None = None,
    limit: int = 50,
) -> list[AttributionEvent]:
    """Newest-first attribution events filtered optionally by `since` and `surface`."""
    if limit <= 0:
        return []
    clauses: list[str] = []
    params: list[object] = []
    if since is not None:
        clauses.append("created_at >= ?")
        params.append(since)
    if surface is not None:
        clauses.append("surface = ?")
        params.append(surface)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM attribution_events{where}"
        " ORDER BY created_at DESC, rowid DESC LIMIT ?",
        tuple(params),
    ).fetchall()
    return [_row_to_event(row) for row in rows]


def for_card(database: sqlite3.Connection, card_id: str) -> list[AttributionEvent]:
    """All attribution events for `card_id`, oldest first."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM attribution_events WHERE card_id = ?"
        " ORDER BY created_at ASC, rowid ASC",
        (card_id,),
    ).fetchall()
    return [_row_to_event(row) for row in rows]


def reconcile_saved_drafts(
    database: sqlite3.Connection,
    *,
    sent_thread_ids: Collection[str],
    now: float,
    window_seconds: float = 48 * 3600,
) -> list[AttributionEvent]:
    """Record `saved_draft_sent` attribution events for saved drafts whose thread or id was sent."""
    sent = {item for item in sent_thread_ids if item}
    if not sent:
        return []
    cutoff = now - window_seconds
    created: list[AttributionEvent] = []
    with transaction(database):
        already_recorded = {
            str(row[0])
            for row in database.execute(
                "SELECT card_id FROM attribution_events"
                " WHERE outcome = 'saved_draft_sent' AND card_id IS NOT NULL"
            ).fetchall()
        }
        rows = database.execute(
            "SELECT id, session_id, thread_id, draft_id FROM saved_drafts"
            " WHERE at >= ? AND at <= ? ORDER BY at ASC, rowid ASC",
            (cutoff, now),
        ).fetchall()
        for row in rows:
            saved_id = str(row[0])
            session_id = str(row[1])
            thread_id = None if row[2] is None else str(row[2])
            draft_id = None if row[3] is None else str(row[3])
            if saved_id in already_recorded:
                continue
            matched = (
                (thread_id is not None and thread_id in sent)
                or (draft_id is not None and draft_id in sent)
                or saved_id in sent
            )
            if not matched:
                continue
            event = AttributionEvent(
                id=f"attr_{uuid.uuid4().hex[:12]}",
                run_id=None,
                session_id=session_id,
                card_id=saved_id,
                card_kind="email.send",
                surface="saved_drafts",
                routine_id=None,
                skills=(),
                subagents=(),
                harness_entries=(),
                outcome="saved_draft_sent",
                edit_ratio=None,
                edit_summary=None,
                non_pick_reason=None,
                created_at=now,
            )
            _insert(database, event)
            already_recorded.add(saved_id)
            created.append(event)
    return created
