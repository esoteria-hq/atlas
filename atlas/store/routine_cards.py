"""The Routine cards a conversation shows: each routine `UpdateRoutine` saved or changed there,
once, in the order first shown, whatever has happened to it since."""

import sqlite3


def shown(database: sqlite3.Connection, session_id: str, routine_id: str, now: float) -> None:
    """The conversation shows this routine's card from now on; showing it again changes nothing."""
    database.execute(
        "INSERT OR IGNORE INTO routine_cards VALUES (?,?,?)", (session_id, routine_id, now)
    )


def in_session(database: sqlite3.Connection, session_id: str) -> list[str]:
    """The routines whose cards the conversation shows, first shown first."""
    return [
        str(row[0])
        for row in database.execute(
            "SELECT routine_id FROM routine_cards WHERE session_id=? ORDER BY shown_at, rowid",
            (session_id,),
        )
    ]
