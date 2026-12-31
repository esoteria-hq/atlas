"""Persistent Teammates: each owns a dedicated conversation session, profile, memory, and
routines; one Primary teammate, named Atlas until the user renames it, always exists."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from atlas import config
from atlas.memory import forget as memory_forget
from atlas.model_settings import Effort
from atlas.skills import teammate_skills
from atlas.store import sessions, waits
from atlas.store.chat_options import UNSET, ChatOptions, Unset
from atlas.store.db import transaction
from atlas.store.forgetting import Forgetting, Phase, Step

PRIMARY_NAME = "Atlas"
PRIMARY_LABEL = "Primary"
DEFAULT_AVATAR_COLOR = "ink"
DEFAULT_AVATAR_SHAPE = "circle"

_COLUMNS = (
    "id, name, label, description, avatar_color, avatar_shape, is_primary, hidden, pinned,"
    " session_id, model_override, effort_override, created_by_teammate_id, created_at,"
    " updated_at, deleted, template_slug"
)


@dataclass(frozen=True)
class Teammate:
    """One persistent Teammate backed by its own `chat_mode='teammate'` session."""

    id: str
    name: str
    label: str
    description: str
    avatar_color: str
    avatar_shape: str
    is_primary: bool
    hidden: bool
    pinned: bool
    session_id: str
    model_override: str | None
    effort_override: Effort | None
    created_by_teammate_id: str | None
    created_at: float
    updated_at: float
    deleted: bool
    template_slug: str | None = None


_AT_WORK = tuple(sorted(waits.AT_WORK))


@dataclass(frozen=True)
class TeammateStatus:
    """Live operational status for one active Teammate."""

    working: bool = False
    coding_count: int = 0
    waiting_count: int = 0
    last_activity_at: float | None = None


@dataclass(frozen=True)
class TeammateCreateOptions:
    """Fields for creating a new Teammate."""

    name: str
    label: str = ""
    description: str = ""
    avatar_color: str = DEFAULT_AVATAR_COLOR
    avatar_shape: str = DEFAULT_AVATAR_SHAPE
    is_primary: bool = False
    model_override: str | None = None
    effort_override: Effort | None = None
    created_by_teammate_id: str | None = None
    template_slug: str | None = None


@dataclass(frozen=True)
class TeammateUpdateOptions:
    """Partial update fields for an existing Teammate (`UNSET` leaves a field unchanged)."""

    name: str | Unset = UNSET
    label: str | Unset = UNSET
    description: str | Unset = UNSET
    avatar_color: str | Unset = UNSET
    avatar_shape: str | Unset = UNSET
    hidden: bool | Unset = UNSET
    pinned: bool | Unset = UNSET
    model_override: str | None | Unset = UNSET
    effort_override: Effort | None | Unset = UNSET


def _from_row(row: tuple[Any, ...]) -> Teammate:
    return Teammate(
        id=str(row[0]),
        name=str(row[1]),
        label=str(row[2]),
        description=str(row[3]),
        avatar_color=str(row[4]),
        avatar_shape=str(row[5]),
        is_primary=bool(row[6]),
        hidden=bool(row[7]),
        pinned=bool(row[8]),
        session_id=str(row[9]),
        model_override=str(row[10]) if row[10] is not None else None,
        effort_override=row[11],
        created_by_teammate_id=str(row[12]) if row[12] is not None else None,
        created_at=float(row[13]),
        updated_at=float(row[14]),
        deleted=bool(row[15]),
        template_slug=str(row[16]) if len(row) > 16 and row[16] is not None else None,
    )


def _clean_name(raw: str) -> str:
    cleaned = " ".join(raw.split())
    if not cleaned:
        raise ValueError("Teammate name cannot be empty.")
    return cleaned


def _attach_unassigned_routines(database: sqlite3.Connection, teammate_id: str) -> None:
    database.execute(
        "UPDATE routines SET teammate_id = ? WHERE deleted = 0 AND teammate_id IS NULL",
        (teammate_id,),
    )


def _new_teammate_session(
    database: sqlite3.Connection,
    *,
    name: str,
    model_override: str | None,
    effort_override: Effort | None,
    now: float,
) -> str:
    session_id = str(uuid.uuid4())
    sessions.create_session(
        database,
        session_id,
        source="chat",
        model=config.language_model().model,
        now=now,
        chat_options=ChatOptions(
            chat_mode="teammate",
            model_override=model_override,
            effort_override=effort_override,
        ),
    )
    sessions.set_title(database, session_id, name, source="derived")
    return session_id


def ensure_primary(database: sqlite3.Connection, *, now: float) -> Teammate:
    """Idempotently ensure one active Primary teammate exists and owns unassigned
    active routines."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM teammates WHERE deleted = 0 AND is_primary = 1 LIMIT 1"
    ).fetchone()
    if row is not None:
        primary = _from_row(row)
        with transaction(database):
            _attach_unassigned_routines(database, primary.id)
        return primary

    existing = database.execute(
        f"SELECT {_COLUMNS} FROM teammates WHERE deleted = 0 ORDER BY created_at ASC LIMIT 1"
    ).fetchone()
    if existing is not None:
        promoted = set_primary(database, str(existing[0]), now=now)
        with transaction(database):
            _attach_unassigned_routines(database, promoted.id)
        return promoted

    primary = create_teammate(
        database,
        TeammateCreateOptions(
            name=PRIMARY_NAME,
            label=PRIMARY_LABEL,
            avatar_color=DEFAULT_AVATAR_COLOR,
            avatar_shape=DEFAULT_AVATAR_SHAPE,
            is_primary=True,
        ),
        now=now,
    )
    with transaction(database):
        _attach_unassigned_routines(database, primary.id)
    return primary


def create_teammate(
    database: sqlite3.Connection, options: TeammateCreateOptions, *, now: float
) -> Teammate:
    """Create a new Teammate and its dedicated `chat_mode='teammate'` session atomically."""
    name = _clean_name(options.name)
    if find_by_name(database, name) is not None:
        raise ValueError(f"A teammate named {name!r} already exists.")
    teammate_id = f"tm_{uuid.uuid4().hex[:12]}"
    with transaction(database):
        session_id = _new_teammate_session(
            database,
            name=name,
            model_override=options.model_override,
            effort_override=options.effort_override,
            now=now,
        )
        if options.is_primary:
            database.execute(
                "UPDATE teammates SET is_primary = 0, updated_at = ? WHERE is_primary = 1",
                (now,),
            )
        database.execute(
            "INSERT INTO teammates ("
            "id, name, label, description, avatar_color, avatar_shape, is_primary, hidden,"
            " pinned, session_id, model_override, effort_override, created_by_teammate_id,"
            " created_at, updated_at, deleted, template_slug"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, ?, ?, ?, 0, ?)",
            (
                teammate_id,
                name,
                options.label.strip(),
                options.description.strip(),
                options.avatar_color.strip() or DEFAULT_AVATAR_COLOR,
                options.avatar_shape.strip() or DEFAULT_AVATAR_SHAPE,
                int(options.is_primary),
                session_id,
                options.model_override,
                options.effort_override,
                options.created_by_teammate_id,
                now,
                now,
                options.template_slug,
            ),
        )
    created = get_teammate(database, teammate_id)
    assert created is not None
    return created


def get_primary(database: sqlite3.Connection) -> Teammate | None:
    """Return the active Primary teammate without auto-seeding, or None."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM teammates WHERE deleted = 0 AND is_primary = 1 LIMIT 1"
    ).fetchone()
    return _from_row(row) if row else None


def get_teammate(database: sqlite3.Connection, teammate_id: str) -> Teammate | None:
    """Return an active (non-deleted) Teammate by id, or None."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM teammates WHERE id = ? AND deleted = 0", (teammate_id,)
    ).fetchone()
    return _from_row(row) if row else None


def find_by_session(database: sqlite3.Connection, session_id: str) -> Teammate | None:
    """Return the active Teammate owning `session_id`, or None."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM teammates WHERE session_id = ? AND deleted = 0", (session_id,)
    ).fetchone()
    return _from_row(row) if row else None


def find_by_name(database: sqlite3.Connection, name: str) -> Teammate | None:
    """Case-insensitive active match by Teammate name; "Primary" also finds the Primary teammate,
    whose name was once that."""
    needle = " ".join(name.split()).casefold()
    if not needle:
        return None
    row = database.execute(
        f"SELECT {_COLUMNS} FROM teammates WHERE deleted = 0 AND lower(name) = ? LIMIT 1",
        (needle,),
    ).fetchone()
    if row is None and needle == "primary":
        return get_primary(database)
    return _from_row(row) if row else None


def list_teammates(database: sqlite3.Connection, *, include_hidden: bool = False) -> list[Teammate]:
    """List active Teammates: Primary first, then pinned, then creation order."""
    where = "deleted = 0" if include_hidden else "deleted = 0 AND hidden = 0"
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM teammates WHERE {where}"
        " ORDER BY is_primary DESC, pinned DESC, created_at ASC, id ASC"
    ).fetchall()
    return [_from_row(row) for row in rows]


def _resolve_text_updates(
    database: sqlite3.Connection, current: Teammate, options: TeammateUpdateOptions
) -> dict[str, Any]:
    changes: dict[str, Any] = {}
    if not isinstance(options.name, Unset):
        cleaned = _clean_name(options.name)
        clash = find_by_name(database, cleaned)
        if clash is not None and clash.id != current.id:
            raise ValueError(f"A teammate named {cleaned!r} already exists.")
        changes["name"] = cleaned
    if not isinstance(options.label, Unset):
        changes["label"] = options.label.strip()
    if not isinstance(options.description, Unset):
        changes["description"] = options.description.strip()
    if not isinstance(options.avatar_color, Unset):
        changes["avatar_color"] = options.avatar_color.strip() or DEFAULT_AVATAR_COLOR
    if not isinstance(options.avatar_shape, Unset):
        changes["avatar_shape"] = options.avatar_shape.strip() or DEFAULT_AVATAR_SHAPE
    return changes


def _resolve_updates(
    database: sqlite3.Connection, current: Teammate, options: TeammateUpdateOptions
) -> dict[str, Any]:
    changes = _resolve_text_updates(database, current, options)
    if not isinstance(options.hidden, Unset):
        if options.hidden and current.is_primary:
            raise ValueError("The primary teammate cannot be hidden.")
        changes["hidden"] = int(options.hidden)
    if not isinstance(options.pinned, Unset):
        changes["pinned"] = int(options.pinned)
    if not isinstance(options.model_override, Unset):
        changes["model_override"] = options.model_override
    if not isinstance(options.effort_override, Unset):
        changes["effort_override"] = options.effort_override
    return changes


def update_teammate(
    database: sqlite3.Connection,
    teammate_id: str,
    options: TeammateUpdateOptions,
    *,
    now: float,
) -> Teammate:
    """Update a Teammate's mutable fields and sync model/effort overrides to its session."""
    current = get_teammate(database, teammate_id)
    if current is None:
        raise LookupError(f"No teammate {teammate_id!r}.")
    changes = _resolve_updates(database, current, options)
    if not changes:
        return current
    changes["updated_at"] = now
    assignments = ", ".join(f"{col} = ?" for col in changes)
    with transaction(database):
        database.execute(
            f"UPDATE teammates SET {assignments} WHERE id = ? AND deleted = 0",
            (*changes.values(), teammate_id),
        )
        if "model_override" in changes or "effort_override" in changes:
            sessions.set_model_override(
                database,
                current.session_id,
                model_override=options.model_override,
                effort_override=options.effort_override,
            )
        if "name" in changes:
            sessions.set_title(database, current.session_id, str(changes["name"]), source="derived")
    updated = get_teammate(database, teammate_id)
    assert updated is not None
    return updated


def set_primary(database: sqlite3.Connection, teammate_id: str, *, now: float) -> Teammate:
    """Atomically promote `teammate_id` to Primary and demote the previous Primary."""
    current = get_teammate(database, teammate_id)
    if current is None:
        raise LookupError(f"No teammate {teammate_id!r}.")
    with transaction(database):
        database.execute(
            "UPDATE teammates SET is_primary = 0, updated_at = ? WHERE is_primary = 1 AND id != ?",
            (now, teammate_id),
        )
        database.execute(
            "UPDATE teammates SET is_primary = 1, hidden = 0, updated_at = ?"
            " WHERE id = ? AND deleted = 0",
            (now, teammate_id),
        )
    promoted = get_teammate(database, teammate_id)
    assert promoted is not None
    return promoted


def reset_conversation(database: sqlite3.Connection, teammate_id: str, *, now: float) -> Teammate:
    """Give `teammate_id` a fresh persistent conversation session and rebind its routines, while
    preserving its profile, memory, and routines."""
    current = get_teammate(database, teammate_id)
    if current is None:
        raise LookupError(f"No teammate {teammate_id!r}.")
    with transaction(database):
        new_session_id = _new_teammate_session(
            database,
            name=current.name,
            model_override=current.model_override,
            effort_override=current.effort_override,
            now=now,
        )
        database.execute(
            "UPDATE teammates SET session_id = ?, updated_at = ? WHERE id = ? AND deleted = 0",
            (new_session_id, now, teammate_id),
        )
        database.execute(
            "UPDATE routines SET chat_session_id = ? WHERE teammate_id = ? AND deleted = 0",
            (new_session_id, teammate_id),
        )
    refreshed = get_teammate(database, teammate_id)
    assert refreshed is not None
    return refreshed


def delete_teammate(database: sqlite3.Connection, teammate_id: str, *, now: float) -> None:
    """Soft-delete a Teammate, its own memories and routines, and purge shared memory lines it
    authored. Refuses deleting the sole remaining Primary teammate."""
    current = get_teammate(database, teammate_id)
    if current is None:
        raise LookupError(f"No teammate {teammate_id!r}.")
    other = database.execute(
        "SELECT id FROM teammates WHERE deleted = 0 AND id != ?"
        " ORDER BY pinned DESC, created_at ASC, id ASC LIMIT 1",
        (teammate_id,),
    ).fetchone()
    if current.is_primary and other is None:
        raise ValueError("Cannot delete the sole remaining primary teammate.")
    with transaction(database):
        if current.is_primary and other is not None:
            database.execute(
                "UPDATE teammates SET is_primary = 1, hidden = 0, updated_at = ? WHERE id = ?",
                (now, str(other[0])),
            )
        database.execute(
            "UPDATE teammates SET deleted = 1, is_primary = 0, pinned = 0, updated_at = ?"
            " WHERE id = ?",
            (now, teammate_id),
        )
        database.execute(
            "UPDATE teammate_memories SET deleted = 1 WHERE teammate_id = ? AND deleted = 0",
            (teammate_id,),
        )
        database.execute(
            "UPDATE teammate_outcome_readings SET deleted = 1 "
            "WHERE deleted = 0 AND outcome_id IN "
            "(SELECT id FROM teammate_outcomes WHERE teammate_id = ?)",
            (teammate_id,),
        )
        database.execute(
            "UPDATE teammate_outcome_cards SET state = 'superseded', resolved_at = ? "
            "WHERE teammate_id = ? AND state = 'pending'",
            (now, teammate_id),
        )
        database.execute(
            "UPDATE teammate_outcomes SET deleted = 1, pending_approval_json = NULL, "
            "updated_at = ? WHERE teammate_id = ? AND deleted = 0",
            (now, teammate_id),
        )
        database.execute(
            "UPDATE routines SET deleted = 1, enabled = 0, next_at = NULL"
            " WHERE teammate_id = ? AND deleted = 0",
            (teammate_id,),
        )
    memory_forget.forget_by_teammate(teammate_id, now=now)
    teammate_skills.delete_all(teammate_id)


def counts_by_teammate(database: sqlite3.Connection) -> tuple[dict[str, int], dict[str, int]]:
    """Return `(memory_counts, routine_counts)` for active items grouped by `teammate_id`."""
    mem_rows = database.execute(
        "SELECT teammate_id, COUNT(*) FROM teammate_memories WHERE deleted = 0 GROUP BY teammate_id"
    ).fetchall()
    routine_rows = database.execute(
        "SELECT teammate_id, COUNT(*) FROM routines"
        " WHERE deleted = 0 AND teammate_id IS NOT NULL GROUP BY teammate_id"
    ).fetchall()
    return (
        {str(row[0]): int(row[1]) for row in mem_rows},
        {str(row[0]): int(row[1]) for row in routine_rows},
    )


def _by_sessions(database: sqlite3.Connection, session_ids: Sequence[str]) -> dict[str, Teammate]:
    """Batch-resolve active Teammates keyed by `session_id`."""
    unique = sorted({sid for sid in session_ids if sid})
    if not unique:
        return {}
    marks = ",".join("?" for _ in unique)
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM teammates WHERE deleted = 0 AND session_id IN ({marks})",
        unique,
    ).fetchall()
    return {member.session_id: member for row in rows for member in (_from_row(row),)}


def by_approval_cards(
    database: sqlite3.Connection, card_sessions: Sequence[tuple[str, str]]
) -> dict[str, Teammate]:
    """Batch-resolve the owning active Teammate for each `(card_id, session_id)`, falling back to
    the card's routine's `teammate_id` when the card still sits on a routine task."""
    if not card_sessions:
        return {}
    session_owners = _by_sessions(database, [sid for _, sid in card_sessions])
    resolved: dict[str, Teammate] = {}
    unresolved: list[str] = []
    for card_id, session_id in card_sessions:
        owner = session_owners.get(session_id)
        if owner is not None:
            resolved[card_id] = owner
        else:
            unresolved.append(card_id)
    if not unresolved:
        return resolved

    marks = ",".join("?" for _ in unresolved)
    rows = database.execute(
        "WITH RECURSIVE up(card_id, id, parent_id) AS ("
        "SELECT r.card_id, t.id, t.parent_id FROM action_reviews r "
        f"JOIN tasks t ON t.id = r.task_id WHERE r.card_id IN ({marks}) "
        "UNION ALL "
        "SELECT u.card_id, t.id, t.parent_id FROM tasks t JOIN up u ON t.id = u.parent_id) "
        f"SELECT u.card_id, {', '.join(f'tm.{c.strip()}' for c in _COLUMNS.split(','))} "
        "FROM up u "
        "JOIN execution_cards ec ON ec.task_id = u.id "
        "JOIN routines rt ON rt.id = ec.routine_id "
        "JOIN teammates tm ON tm.id = rt.teammate_id "
        "WHERE u.parent_id IS NULL AND rt.deleted = 0 AND tm.deleted = 0",
        unresolved,
    ).fetchall()
    for row in rows:
        card_id = str(row[0])
        if card_id not in resolved:
            resolved[card_id] = _from_row(row[1:])
    return resolved


def _active_coding_counts(database: sqlite3.Connection) -> dict[str, int]:
    """Count distinct active delegated Atlas Code sessions per active Teammate."""
    marks = ",".join("?" for _ in _AT_WORK)
    rows = database.execute(
        "SELECT cr.teammate_id, COUNT(DISTINCT cr.code_session_id) "
        "FROM teammate_code_runs cr "
        "JOIN tasks t ON t.id = cr.code_task_id "
        "JOIN teammates tm ON tm.id = cr.teammate_id "
        "WHERE tm.deleted = 0 AND cr.delivered_at IS NULL AND t.superseded = 0 "
        "AND (t.status IN ('queued', 'ready', 'running') "
        f"OR (t.status = 'waiting' AND t.wait_reason IN ({marks}))) "
        "GROUP BY cr.teammate_id",
        _AT_WORK,
    ).fetchall()
    return {str(row[0]): int(row[1]) for row in rows if int(row[1]) > 0}


def status_by_teammate(database: sqlite3.Connection) -> dict[str, TeammateStatus]:
    """Return batched live operational status (`working`, `coding_count`, `waiting_count`,
    `last_activity_at`) for every active Teammate."""
    from atlas.store import teammate_attention

    members = list_teammates(database, include_hidden=True)
    if not members:
        return {}

    coding_counts = _active_coding_counts(database)
    working_ids = {
        str(row[0])
        for row in database.execute(
            "SELECT tm.id FROM teammates tm "
            "JOIN tasks t ON t.session_id = tm.session_id "
            "WHERE tm.deleted = 0 AND t.superseded = 0 "
            "AND t.status IN ('queued', 'ready', 'running') "
            "UNION "
            "SELECT r.teammate_id FROM execution_cards ec "
            "JOIN routines r ON r.id = ec.routine_id "
            "JOIN tasks t ON t.id = ec.task_id "
            "WHERE r.deleted = 0 AND r.teammate_id IS NOT NULL "
            "AND t.superseded = 0 AND t.status IN ('queued', 'ready', 'running')"
        ).fetchall()
    } | set(coding_counts)
    waiting = teammate_attention.waiting_counts(database)
    session_activity = {
        str(row[0]): float(row[1])
        for row in database.execute(
            "SELECT tm.id, s.last_activity_at FROM teammates tm "
            "JOIN sessions s ON s.id = tm.session_id WHERE tm.deleted = 0"
        ).fetchall()
        if row[1] is not None
    }
    routine_activity = {
        str(row[0]): float(row[1])
        for row in database.execute(
            "SELECT r.teammate_id, MAX(t.updated_at) FROM execution_cards ec "
            "JOIN routines r ON r.id = ec.routine_id "
            "JOIN tasks t ON t.id = ec.task_id "
            "WHERE r.deleted = 0 AND r.teammate_id IS NOT NULL "
            "AND t.status IN ('completed', 'failed', 'stopped') "
            "GROUP BY r.teammate_id"
        ).fetchall()
        if row[1] is not None
    }

    code_activity = {
        str(row[0]): float(row[1])
        for row in database.execute(
            "SELECT cr.teammate_id, MAX(t.updated_at) FROM teammate_code_runs cr "
            "JOIN tasks t ON t.id = cr.code_task_id "
            "JOIN teammates tm ON tm.id = cr.teammate_id "
            "WHERE tm.deleted = 0 "
            "GROUP BY cr.teammate_id"
        ).fetchall()
        if row[1] is not None
    }

    statuses: dict[str, TeammateStatus] = {}
    for member in members:
        timestamps = [
            ts
            for ts in (
                session_activity.get(member.id),
                routine_activity.get(member.id),
                code_activity.get(member.id),
            )
            if ts is not None
        ]
        last_activity = max(timestamps) if timestamps else member.updated_at
        statuses[member.id] = TeammateStatus(
            working=member.id in working_ids,
            coding_count=coding_counts.get(member.id, 0),
            waiting_count=waiting.get(member.id, 0),
            last_activity_at=last_activity,
        )
    return statuses


def _forget_all(forgetting: Forgetting) -> None:
    database = forgetting.database
    empty_sessions = [
        str(row[0])
        for row in database.execute(
            "SELECT t.session_id FROM teammates t"
            " JOIN sessions s ON s.id = t.session_id"
            " WHERE s.message_count = 0"
        ).fetchall()
    ]
    with transaction(database):
        database.execute("UPDATE routines SET teammate_id = NULL WHERE teammate_id IS NOT NULL")
        database.execute("DELETE FROM teammate_outcome_cards")
        database.execute("DELETE FROM teammate_outcome_readings")
        database.execute("DELETE FROM teammate_outcomes")
        database.execute("DELETE FROM teammate_memories")
        database.execute("DELETE FROM teammates")
    for session_id in empty_sessions:
        sessions.delete_session(database, session_id, now=forgetting.now)


FORGETTING = (Step("teammates", Phase.BEFORE_THE_SESSIONS, _forget_all),)
