"""The conversation each coding program (Claude Code, Codex, an ACP harness) keeps of an Atlas Code
chat, and how far into the chat it has read. Atlas's own record of the chat is the whole of it; a
program that worked in only part is told the rest when its turn comes (`harness.code_handover`)."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class ProgramSession:
    """`harness`'s own conversation for a chat: the id it is resumed by, and the last of the chat's
    messages (by id) it was told or wrote."""

    harness: str
    program_session_id: str
    seen_through: int


def get(connection: sqlite3.Connection, session_id: str, harness: str) -> ProgramSession | None:
    row = connection.execute(
        "SELECT harness, program_session_id, seen_through FROM code_program_sessions"
        " WHERE session_id = ? AND harness = ?",
        (session_id, harness),
    ).fetchone()
    return ProgramSession(str(row[0]), str(row[1]), int(row[2])) if row is not None else None


def save(
    connection: sqlite3.Connection, session_id: str, program: ProgramSession, *, now: float
) -> None:
    """Keep `program` as its harness's conversation for the chat, in place of any before it."""
    with transaction(connection):
        connection.execute(
            "INSERT INTO code_program_sessions"
            " (session_id, harness, program_session_id, seen_through, updated_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (session_id, harness) DO UPDATE SET"
            " program_session_id = excluded.program_session_id,"
            " seen_through = excluded.seen_through, updated_at = excluded.updated_at",
            (session_id, program.harness, program.program_session_id, program.seen_through, now),
        )


def read_everything(
    connection: sqlite3.Connection, session_id: str, harness: str, *, now: float
) -> None:
    """`harness` has read the chat to its end, as after a turn of its own is stored."""
    with transaction(connection):
        connection.execute(
            "UPDATE code_program_sessions SET updated_at = ?, seen_through = COALESCE("
            "(SELECT MAX(id) FROM messages WHERE session_id = ?), seen_through)"
            " WHERE session_id = ? AND harness = ?",
            (now, session_id, session_id, harness),
        )


def keep_imported(
    connection: sqlite3.Connection, session_id: str, harness: str, imported: str, *, now: float
) -> None:
    """The chat was read in from `harness`'s conversation `imported`: switched to that program, it
    goes on there."""
    save(connection, session_id, ProgramSession(harness, imported, seen_through=0), now=now)
    read_everything(connection, session_id, harness, now=now)


def forget(connection: sqlite3.Connection, session_id: str, harness: str | None = None) -> None:
    """Drop `harness`'s conversation for the chat, or with None every program's, as when the chat
    moves to another folder or computer: the next turn starts afresh, told the whole chat."""
    with transaction(connection):
        connection.execute(
            "DELETE FROM code_program_sessions WHERE session_id = ? AND (? IS NULL OR harness = ?)",
            (session_id, harness, harness),
        )


def imported(connection: sqlite3.Connection) -> frozenset[tuple[str, str]]:
    """Every conversation of a program that Atlas already holds as a chat: `(harness, id)`."""
    rows = connection.execute(
        "SELECT harness, program_session_id FROM code_program_sessions"
    ).fetchall()
    return frozenset((str(row[0]), str(row[1])) for row in rows)
