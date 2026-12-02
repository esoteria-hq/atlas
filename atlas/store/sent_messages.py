"""The messages the user sent under the desktop's own id (`client_message_id`), each with the id
it was stored under and how it landed, so the same id sent again is never run twice."""

import sqlite3
from dataclasses import dataclass
from typing import cast

from atlas.store.lifecycles import SentMessageStatus as Landed


@dataclass(frozen=True)
class SentMessage:
    message_id: int
    status: Landed


def record(
    database: sqlite3.Connection,
    session_id: str,
    client_message_id: str,
    message_id: int,
    status: Landed,
) -> None:
    """Note that the message sent under `client_message_id` is stored as `message_id`. Call it in
    the transaction that stores the message, so one is never kept without the other."""
    database.execute(
        "INSERT INTO sent_messages (session_id, client_message_id, message_id, status) "
        "VALUES (?, ?, ?, ?)",
        (session_id, client_message_id, message_id, status),
    )


def find(
    database: sqlite3.Connection, session_id: str, client_message_id: str
) -> SentMessage | None:
    """The message sent under `client_message_id`, once it is stored; None before, or never."""
    row = database.execute(
        "SELECT message_id, status FROM sent_messages "
        "WHERE session_id = ? AND client_message_id = ?",
        (session_id, client_message_id),
    ).fetchone()
    return None if row is None else SentMessage(row[0], cast(Landed, row[1]))
