"""SQLite persistence and lifecycle state machine for @1Password brokered login request cards.

Zero plaintext credentials (usernames, passwords, TOTP codes, or pairing secrets) are ever
persisted here; approved credentials live strictly in memory inside `onepassword_leases`.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections.abc import Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.chat_lifecycles import ONEPASSWORD_LOGIN_REQUESTS
from atlas.store.db import transaction

type RequestStatus = Literal[
    "pending", "approved", "declined", "expired", "ended", "filling", "filled", "failed"
]
type LoginPart = Literal["username", "password", "totp"]

_COLUMNS = (
    "id, session_id, task_id, tool_call_id, goal, reason, requested_logins_json, "
    "status, expires_at, error_code, error_message, created_at, updated_at"
)


@dataclass(frozen=True, slots=True)
class RequestedLoginSpec:
    """Non-secret description of one login slot a `@1Password` request card asks the user for."""

    site: str
    origin: str
    label: str
    parts: tuple[LoginPart, ...]


@dataclass(frozen=True, slots=True)
class NewLoginRequest:
    """Inputs required to record a new `pending` 1Password login card row."""

    session_id: str
    task_id: str | None
    tool_call_id: str
    goal: str
    reason: str
    logins: Sequence[RequestedLoginSpec]
    expires_at: float
    request_id: str | None = None


@dataclass(frozen=True, slots=True)
class OnePasswordLoginRequest:
    """Persisted metadata and current lifecycle state of one brokered 1Password login card."""

    id: str
    session_id: str
    task_id: str | None
    tool_call_id: str
    goal: str
    reason: str
    logins: tuple[RequestedLoginSpec, ...]
    status: RequestStatus
    expires_at: float
    error_code: str | None
    error_message: str | None
    created_at: float
    updated_at: float


def _encode_logins(logins: Sequence[RequestedLoginSpec]) -> str:
    payload = [
        {
            "site": login.site,
            "origin": login.origin,
            "label": login.label,
            "parts": list(login.parts),
        }
        for login in logins
    ]
    return json.dumps(payload, ensure_ascii=False)


def _decode_logins(raw: str) -> tuple[RequestedLoginSpec, ...]:
    items: object = json.loads(raw)
    if not isinstance(items, list):
        return ()
    specs: list[RequestedLoginSpec] = []
    for item in cast(list[object], items):
        if not isinstance(item, dict):
            continue
        item_dict = cast(dict[str, object], item)
        raw_parts = item_dict.get("parts")
        parts: list[LoginPart] = []
        if isinstance(raw_parts, list):
            parts.extend(
                part
                for part in cast(list[object], raw_parts)
                if part in ("username", "password", "totp")
            )
        specs.append(
            RequestedLoginSpec(
                site=str(item_dict.get("site", "")),
                origin=str(item_dict.get("origin", "")),
                label=str(item_dict.get("label", "")),
                parts=tuple(parts),
            )
        )
    return tuple(specs)


def _row_to_request(row: tuple[object, ...]) -> OnePasswordLoginRequest:
    (
        request_id,
        session_id,
        task_id,
        tool_call_id,
        goal,
        reason,
        requested_logins_json,
        status,
        expires_at,
        error_code,
        error_message,
        created_at,
        updated_at,
    ) = row
    return OnePasswordLoginRequest(
        id=str(request_id),
        session_id=str(session_id),
        task_id=str(task_id) if task_id is not None else None,
        tool_call_id=str(tool_call_id),
        goal=str(goal),
        reason=str(reason),
        logins=_decode_logins(str(requested_logins_json)),
        status=cast(RequestStatus, str(status)),
        expires_at=float(cast(float | int, expires_at)),
        error_code=str(error_code) if error_code is not None else None,
        error_message=str(error_message) if error_message is not None else None,
        created_at=float(cast(float | int, created_at)),
        updated_at=float(cast(float | int, updated_at)),
    )


def create_request(
    database: sqlite3.Connection,
    *,
    spec: NewLoginRequest,
    now: float,
) -> OnePasswordLoginRequest:
    """Insert a new `pending` 1Password login approval card into SQLite."""
    assigned_id = spec.request_id or f"opreq-{uuid.uuid4().hex[:16]}"
    with transaction(database):
        database.execute(
            f"INSERT INTO onepassword_login_requests ({_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL, NULL, ?, ?)",
            (
                assigned_id,
                spec.session_id,
                spec.task_id,
                spec.tool_call_id,
                spec.goal,
                spec.reason,
                _encode_logins(spec.logins),
                spec.expires_at,
                now,
                now,
            ),
        )
    created = find_request(database, assigned_id)
    assert created is not None
    return created


def find_request(database: sqlite3.Connection, request_id: str) -> OnePasswordLoginRequest | None:
    """Look up a brokered 1Password login card by its ID."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM onepassword_login_requests WHERE id = ?",
        (request_id,),
    ).fetchone()
    return _row_to_request(row) if row is not None else None


def of_call(
    database: sqlite3.Connection, session_id: str, tool_call_id: str
) -> OnePasswordLoginRequest | None:
    """Look up the 1Password login card created by `tool_call_id` in `session_id`."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM onepassword_login_requests "
        "WHERE session_id = ? AND tool_call_id = ?",
        (session_id, tool_call_id),
    ).fetchone()
    return _row_to_request(row) if row is not None else None


def list_requests(
    database: sqlite3.Connection,
    *,
    session_id: str | None = None,
    task_id: str | None = None,
) -> list[OnePasswordLoginRequest]:
    """List brokered 1Password login cards ordered oldest first."""
    clauses: list[str] = []
    args: list[object] = []
    if session_id is not None:
        clauses.append("session_id = ?")
        args.append(session_id)
    if task_id is not None:
        clauses.append("task_id = ?")
        args.append(task_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM onepassword_login_requests {where} "
        "ORDER BY created_at ASC, rowid ASC",
        args,
    ).fetchall()
    return [_row_to_request(row) for row in rows]


@dataclass(frozen=True, slots=True)
class _MoveArgs:
    request_id: str
    target: RequestStatus
    now: float
    sources: Sequence[RequestStatus] | None = None
    error: tuple[str, str] | None = None


def _move_and_read(
    database: sqlite3.Connection,
    move: _MoveArgs,
) -> OnePasswordLoginRequest | None:
    error_code, error_message = move.error if move.error is not None else (None, None)
    with transaction(database):
        moved = ONEPASSWORD_LOGIN_REQUESTS.move(
            database,
            move.request_id,
            move.target,
            sources=move.sources,
            sets={
                "error_code": error_code,
                "error_message": error_message,
                "updated_at": move.now,
            },
        )
    if not moved:
        return None
    return find_request(database, move.request_id)


def approve_request(
    database: sqlite3.Connection, request_id: str, *, now: float
) -> OnePasswordLoginRequest | None:
    """Transition a `pending` request to `approved`."""
    return _move_and_read(database, _MoveArgs(request_id, "approved", now, sources=("pending",)))


def decline_request(
    database: sqlite3.Connection, request_id: str, *, now: float
) -> OnePasswordLoginRequest | None:
    """Transition a `pending` request to `declined`."""
    return _move_and_read(database, _MoveArgs(request_id, "declined", now, sources=("pending",)))


def mark_filling(
    database: sqlite3.Connection, request_id: str, *, now: float
) -> OnePasswordLoginRequest | None:
    """Transition an `approved` or `failed` request to `filling`."""
    return _move_and_read(database, _MoveArgs(request_id, "filling", now))


def mark_filled(
    database: sqlite3.Connection, request_id: str, *, now: float
) -> OnePasswordLoginRequest | None:
    """Transition a `filling` request to `filled`."""
    return _move_and_read(database, _MoveArgs(request_id, "filled", now))


def mark_failed(
    database: sqlite3.Connection,
    request_id: str,
    *,
    error_code: str,
    error_message: str,
    now: float,
) -> OnePasswordLoginRequest | None:
    """Transition a `filling` request to `failed` with a structured error code and message."""
    return _move_and_read(
        database, _MoveArgs(request_id, "failed", now, error=(error_code, error_message))
    )


def mark_expired(
    database: sqlite3.Connection,
    request_id: str,
    *,
    now: float,
    error_code: str = "approval_expired",
    error_message: str = "1Password login approval expired after 10 minutes.",
) -> OnePasswordLoginRequest | None:
    """Transition an active request to `expired` cleanly."""
    return _move_and_read(
        database, _MoveArgs(request_id, "expired", now, error=(error_code, error_message))
    )


def retry_fill(
    database: sqlite3.Connection, request_id: str, *, now: float
) -> OnePasswordLoginRequest | None:
    """Clear a transient failure on a `failed` request so fill can be attempted again."""
    return _move_and_read(database, _MoveArgs(request_id, "approved", now, sources=("failed",)))


def end_waiting_requests(
    database: sqlite3.Connection,
    session_id: str,
    *,
    now: float,
    task_ids: AbstractSet[str] | None = None,
) -> list[OnePasswordLoginRequest]:
    """End unresolved waiting requests in `session_id` (optionally scoped to `task_ids`)."""
    ended: list[OnePasswordLoginRequest] = []
    allowed_statuses: set[RequestStatus] = (
        {"pending"} if task_ids is None else {"pending", "approved", "filling", "failed"}
    )
    with transaction(database):
        for req in list_requests(database, session_id=session_id):
            if task_ids is not None and req.task_id not in task_ids:
                continue
            if req.status not in allowed_statuses:
                continue
            updated = _move_and_read(database, _MoveArgs(req.id, "ended", now))
            if updated is not None:
                ended.append(updated)
    return ended
