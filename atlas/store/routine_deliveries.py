"""What a routine delivered: its runs' cards that came in front of the user, with their full text.
A quiet run never came in front of the user, so it delivered nothing. Read by a run through
UpdateRoutineProgress."""

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Delivery:
    task_id: str
    # When its card first came in front of the user.
    delivered_at: float
    title: str
    # What its card says happened, or, with nothing said there, the run's result.
    text: str
    your_move: str


def delivered(
    database: sqlite3.Connection,
    routine_id: str,
    *,
    since: float,
    leave_out: str,
    offset: int,
    limit: int,
) -> tuple[list[Delivery], bool]:
    """The routine's deliveries since `since`, newest first, from `offset`, at most `limit`, and
    whether more follow. `leave_out` is the run asking, which has delivered nothing yet."""
    rows = database.execute(
        "SELECT c.task_id,c.shown_at,c.title,COALESCE(NULLIF(TRIM(c.communication),''),"
        "CASE WHEN t.status='completed' THEN t.result END,''),c.your_move "
        "FROM execution_cards c JOIN tasks t ON t.id=c.task_id "
        "WHERE c.routine_id=? AND c.shown_at>=? AND c.task_id<>? "
        "ORDER BY c.shown_at DESC,c.task_id DESC LIMIT ? OFFSET ?",
        (routine_id, since, leave_out, limit + 1, offset),
    ).fetchall()
    deliveries = [
        Delivery(
            task_id=row[0],
            delivered_at=row[1],
            title=row[2],
            text=row[3].strip(),
            your_move=row[4],
        )
        for row in rows[:limit]
    ]
    return deliveries, len(rows) > limit
