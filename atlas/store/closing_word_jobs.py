"""The coding jobs whose cards show under words a run ended on that the harness sent for it
(`harness.speaking`): the jobs its turn worked on, kept by the stored message, as a SendToUser
call keeps the jobs it lists in its arguments."""

import sqlite3
from collections.abc import Sequence


def keep(database: sqlite3.Connection, message_id: int, job_ids: Sequence[str]) -> None:
    """The words stored as `message_id` show the cards of `job_ids`, in order. In the transaction
    that marks them sent."""
    database.executemany(
        "INSERT OR REPLACE INTO closing_word_jobs (message_id, position, job_id) VALUES (?, ?, ?)",
        [(message_id, position, job_id) for position, job_id in enumerate(job_ids)],
    )


def in_session(database: sqlite3.Connection, session_id: str) -> dict[int, tuple[str, ...]]:
    """The jobs each message of the session that has any shows the cards of, by message id."""
    rows = database.execute(
        "SELECT c.message_id, c.job_id FROM closing_word_jobs c JOIN messages m "
        "ON m.id = c.message_id WHERE m.session_id = ? ORDER BY c.message_id, c.position",
        (session_id,),
    ).fetchall()
    shown: dict[int, tuple[str, ...]] = {}
    for message_id, job_id in rows:
        shown[message_id] = (*shown.get(message_id, ()), job_id)
    return shown
