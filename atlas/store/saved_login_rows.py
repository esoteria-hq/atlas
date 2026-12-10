"""Saved-login rows: each fill of a saved login a chat made, from the
Vault or a password manager, and each ask before a Vault login fills a website it isn't saved for.
A fill starts `filling` and settles once, `filled` or `failed` with the reason. An ask starts
`asking` and settles once: the user's Allow claims it (`filling`, then as a fill), Don't allow
declines it, or the work it was asked for ended. A fill a restart cut off fails at start-up
(`fail_cut_off`). No value is kept here, the username included: the row names its Vault login,
which is read when the row is shown."""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.db import transaction
from atlas.store.lifecycles import SAVED_LOGIN_ROWS
from atlas.store.lifecycles import SavedLoginRowState as State

type Source = Literal["vault", "1password", "bitwarden"]

CUT_OFF = "Atlas restarted before it finished"


@dataclass(frozen=True)
class SavedLoginRow:
    id: str
    session_id: str
    tool_call_id: str
    task_id: str | None
    source: Source
    vault_entry: str | None
    origin: str
    title: str
    saved_for: tuple[str, ...]
    fields: tuple[dict[str, object], ...]
    state: State
    reason: str
    asked_at: float
    settled_at: float | None


_COLUMNS = (
    "id,session_id,tool_call_id,task_id,source,vault_entry,origin,title,saved_for,fields,state,"
    "reason,asked_at,settled_at"
)


def start(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    task_id: str | None,
    source: Source,
    vault_entry: str | None,
    origin: str,
    title: str,
    now: float,
) -> SavedLoginRow:
    """A fill under way, by the tool call `tool_call_id`; a second in the same call keeps the
    first."""
    return _added(
        database,
        (session_id, tool_call_id, task_id, source, vault_entry, origin, title, "[]", "[]"),
        "filling",
        now,
    )


def ask(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool_call_id: str,
    task_id: str | None,
    vault_entry: str,
    origin: str,
    title: str,
    saved_for: list[str],
    fields: list[dict[str, object]],
    now: float,
) -> SavedLoginRow:
    return _added(
        database,
        (
            session_id,
            tool_call_id,
            task_id,
            "vault",
            vault_entry,
            origin,
            title,
            json.dumps(saved_for),
            json.dumps(fields),
        ),
        "asking",
        now,
    )


def _added(
    database: sqlite3.Connection, values: tuple[object, ...], state: State, now: float
) -> SavedLoginRow:
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO saved_login_rows(id,session_id,tool_call_id,task_id,source,"
            "vault_entry,origin,title,saved_for,fields,state,asked_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (uuid.uuid4().hex, *values, state, now),
        )
    found = of_call(database, str(values[0]), str(values[1]))
    assert found is not None
    return found


def claim(database: sqlite3.Connection, row_id: str) -> bool:
    """The user's Allow on an ask: it starts filling. False when it no longer asks."""
    with transaction(database):
        return SAVED_LOGIN_ROWS.move(database, row_id, "filling", sources=("asking",))


def settle(
    database: sqlite3.Connection, row_id: str, state: State, now: float, *, reason: str = ""
) -> bool:
    """Settle the row once: a fill `filled` or `failed` (with `reason`), an ask `declined` or
    `ended`. False when it was already past that."""
    with transaction(database):
        return SAVED_LOGIN_ROWS.move(
            database, row_id, state, sets={"reason": reason, "settled_at": now}
        )


def fail_cut_off(database: sqlite3.Connection, now: float) -> int:
    """At start-up: fail each fill the last process left `filling`; how many it settled."""
    with transaction(database):
        return database.execute(
            "UPDATE saved_login_rows SET state='failed',reason=?,settled_at=? "
            "WHERE state='filling'",
            (CUT_OFF, now),
        ).rowcount


def asks_in_states(database: sqlite3.Connection, states: tuple[State, ...]) -> list[SavedLoginRow]:
    """Saved-login asks (`task_id` set and `fields != '[]'`) in any of `states`, oldest first."""
    placeholders = ",".join("?" for _ in states)
    return [
        _row(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM saved_login_rows "
            f"WHERE task_id IS NOT NULL AND fields != '[]' AND state IN ({placeholders}) "
            "ORDER BY asked_at,rowid",
            states,
        )
    ]


def find(database: sqlite3.Connection, row_id: str) -> SavedLoginRow | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM saved_login_rows WHERE id=?", (row_id,)
    ).fetchone()
    return _row(row) if row else None


def of_call(database: sqlite3.Connection, session_id: str, call_id: str) -> SavedLoginRow | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM saved_login_rows WHERE session_id=? AND tool_call_id=?",
        (session_id, call_id),
    ).fetchone()
    return _row(row) if row else None


def of_session(database: sqlite3.Connection, session_id: str) -> list[SavedLoginRow]:
    """The session's rows, oldest first."""
    return [
        _row(row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM saved_login_rows WHERE session_id=? ORDER BY asked_at,rowid",
            (session_id,),
        )
    ]


def _row(row: tuple[object, ...]) -> SavedLoginRow:
    return SavedLoginRow(
        id=str(row[0]),
        session_id=str(row[1]),
        tool_call_id=str(row[2]),
        task_id=cast(str | None, row[3]),
        source=cast(Source, row[4]),
        vault_entry=cast(str | None, row[5]),
        origin=str(row[6]),
        title=str(row[7]),
        saved_for=tuple(json.loads(str(row[8]))),
        fields=tuple(json.loads(str(row[9]))),
        state=cast(State, row[10]),
        reason=str(row[11]),
        asked_at=float(cast(float, row[12])),
        settled_at=cast(float | None, row[13]),
    )
