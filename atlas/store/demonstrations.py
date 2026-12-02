"""Profile-owned demonstration state and fenced transitions. The draft, proposal, save and
test columns are no longer written (Atlas learns in the chat); they stay until no kept release
reads them. Forget everything takes the words of one whose session went."""

import sqlite3
from typing import Any

from atlas.store.chat_lifecycles import DEMONSTRATIONS, DemonstrationState
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step


def find(database: sqlite3.Connection, identity: str) -> dict[str, Any] | None:
    cursor = database.execute("SELECT * FROM demonstrations WHERE id = ?", (identity,))
    row = cursor.fetchone()
    return (
        dict(zip((c[0] for c in cursor.description), row, strict=True)) if row is not None else None
    )


_SUMMARY_FIELDS = (
    "id, session_id, task_id, epoch, goal, state, started_at, deadline, detail, partial, "
    "cleanup_pending"
)


def listing(database: sqlite3.Connection, session_id: str | None = None) -> list[dict[str, Any]]:
    """The newest demonstrations, a session's or all of them, without their evidence."""
    cursor = database.execute(
        f"SELECT {_SUMMARY_FIELDS} FROM demonstrations WHERE (? IS NULL OR session_id = ?) "
        "ORDER BY started_at DESC, rowid DESC LIMIT 100",
        (session_id, session_id),
    )
    return [dict(zip((c[0] for c in cursor.description), row, strict=True)) for row in cursor]


def create(database: sqlite3.Connection, **fields: Any) -> None:
    with transaction(database):
        names = list(fields)
        columns, placeholders = ", ".join(names), ", ".join("?" for _ in names)
        database.execute(
            f"INSERT INTO demonstrations ({columns}) VALUES ({placeholders})",
            list(fields.values()),
        )


def change(
    database: sqlite3.Connection,
    identity: str,
    *,
    states: tuple[DemonstrationState, ...],
    **fields: Any,
) -> bool:
    """Only the current lifecycle may commit; cancelled generation cannot revive a draft. A new
    `state` is a move its declaration allows (`lifecycles.DEMONSTRATIONS`) from `states`."""
    if "state" in fields:
        to = fields.pop("state")
        with transaction(database):
            return DEMONSTRATIONS.move(database, identity, to, sources=states, sets=fields)
    assignments = ", ".join(name + " = ?" for name in fields)
    placeholders = ", ".join("?" for _ in states)
    with transaction(database):
        return (
            database.execute(
                f"UPDATE demonstrations SET {assignments} WHERE id = ? "
                f"AND state IN ({placeholders})",
                [*fields.values(), identity, *states],
            ).rowcount
            == 1
        )


def pending(database: sqlite3.Connection) -> list[dict[str, Any]]:
    """Pending work stays visible even when newer finished demonstrations fill the library: a
    recording, one waiting for its chat to be free to learn from it, one being learned from
    (its recording goes once that turn ends), or a deletion to retry."""
    cursor = database.execute(
        "SELECT * FROM demonstrations "
        "WHERE state IN ('recording', 'captured', 'learning', 'generating', 'draft', 'saving') "
        "OR cleanup_pending = 1 "
        "OR (state NOT IN ('saved', 'cancelled') AND NOT EXISTS "
        "(SELECT 1 FROM tasks WHERE tasks.id = demonstrations.task_id))"
    )
    return [dict(zip((c[0] for c in cursor.description), row, strict=True)) for row in cursor]


def forget_unbound(database: sqlite3.Connection) -> None:
    """Forget what each demonstration whose session is gone said and showed: the user's Forget
    everything. Its id, state and task stay, so its recording on the cloud computer is still
    deleted (`teaching_processor.cleanup`)."""
    with transaction(database):
        database.execute(
            "UPDATE demonstrations SET goal='',detail=NULL,evidence='{}',draft='',"
            "save_intent='{}',proposal_content=NULL"
            " WHERE session_id NOT IN (SELECT id FROM sessions)"
        )


FORGETTING = (
    Step(
        "demonstrations",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_unbound(forgetting.database),
    ),
)
