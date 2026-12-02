"""Secret requests (GLOSSARY: Secret): what a chat's run asked the user to save for the cloud
computer's commands, and how each ended. Each waits until the user saves it (Submit), declines it
(Dismiss), or the work it was asked for ends; any of these settles it once. The value typed never
reaches this table: it goes straight to `store.cloud_secrets`."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.chat_lifecycles import SECRET_REQUESTS
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step

type State = Literal["waiting", "saved", "declined", "ended"]

_COLUMNS = (
    "id, session_id, tool_call_id, task_id, name, label, description, state, asked_at, settled_at"
)


@dataclass(frozen=True)
class SecretRequest:
    id: str
    session_id: str
    tool_call_id: str
    task_id: str | None
    name: str
    label: str
    description: str
    state: State
    asked_at: float
    settled_at: float | None = None


def ask(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    task_id: str | None,
    name: str,
    label: str,
    description: str,
    now: float,
) -> SecretRequest:
    asked = SecretRequest(
        uuid.uuid4().hex,
        session_id,
        tool_call_id,
        task_id,
        name,
        label,
        description,
        "waiting",
        now,
    )
    with transaction(database):
        database.execute(
            f"INSERT INTO secret_requests ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                asked.id,
                session_id,
                tool_call_id,
                task_id,
                name,
                label,
                description,
                asked.state,
                now,
                None,
            ),
        )
    return asked


def find(database: sqlite3.Connection, request_id: str) -> SecretRequest | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM secret_requests WHERE id = ?", (request_id,)
    ).fetchone()
    return _request(row) if row else None


def of_call(database: sqlite3.Connection, session_id: str, call_id: str) -> SecretRequest | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM secret_requests WHERE session_id = ? AND tool_call_id = ?",
        (session_id, call_id),
    ).fetchone()
    return _request(row) if row else None


def of_session(database: sqlite3.Connection, session_id: str) -> list[SecretRequest]:
    """The chat's secret requests, oldest first."""
    return [
        _request(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM secret_requests WHERE session_id = ? ORDER BY asked_at, rowid",
            (session_id,),
        )
    ]


def settle(database: sqlite3.Connection, request_id: str, state: State, now: float) -> bool:
    """End a waiting request as `state`; False when it no longer waited, so it settles once."""
    with transaction(database):
        return SECRET_REQUESTS.move(
            database, request_id, state, sources=("waiting",), sets={"settled_at": now}
        )


def _request(row: tuple[object, ...]) -> SecretRequest:
    (
        request_id,
        session_id,
        call_id,
        task_id,
        name,
        label,
        description,
        state,
        asked_at,
        settled_at,
    ) = row
    return SecretRequest(
        str(request_id),
        str(session_id),
        str(call_id),
        cast(str | None, task_id),
        str(name),
        str(label),
        str(description),
        cast(State, state),
        float(cast(float, asked_at)),
        cast(float | None, settled_at),
    )


def forget_unbound(database: sqlite3.Connection) -> None:
    """Forget every request whose session is gone: the user's Forget everything, after the
    sessions it takes."""
    with transaction(database):
        database.execute(
            "DELETE FROM secret_requests WHERE session_id NOT IN (SELECT id FROM sessions)"
        )


FORGETTING = (
    Step(
        "secret requests",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_unbound(forgetting.database),
    ),
)
