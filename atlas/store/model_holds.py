"""Work held while Atlas's AI model can't be called for anyone (its key missing or refused, its
account out of credit)."""

import sqlite3
from dataclasses import dataclass
from typing import Final

from atlas.store import tasks
from atlas.store.db import transaction

MODEL: Final = "model"
ALLOWANCE_USED_UP: Final = "the free week's Model allowance is used up"
TRY_EVERY = 60.0


@dataclass(frozen=True)
class Problem:
    words: str
    since: float
    cause: str | None

    @property
    def allowance_used(self) -> bool:
        return self.cause == ALLOWANCE_USED_UP


def hold(
    database: sqlite3.Connection,
    task: tasks.Task,
    words: str,
    *,
    cause: str,
    now: float,
    raises: bool,
) -> None:
    with transaction(database):
        tasks.pause(database, task, MODEL)
        noted(database, words, cause=cause, now=now, raises=raises)


def noted(
    database: sqlite3.Connection, words: str, *, cause: str, now: float, raises: bool
) -> None:
    """Kept from its first sighting until the model works; raised when `raises`, or when first met
    `TRY_EVERY` seconds or more before `now`, and raised until it is cleared."""
    with transaction(database):
        database.execute(
            "INSERT INTO model_problem(id,problem,cause,since,tried_at,raised) "
            "VALUES(1,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET problem=excluded.problem,cause=excluded.cause,"
            "tried_at=excluded.tried_at,"
            "raised=MAX(model_problem.raised,excluded.raised,excluded.tried_at>=since+?)",
            (words, cause, now, now, int(raises), TRY_EVERY),
        )


def problem(database: sqlite3.Connection) -> Problem | None:
    row = database.execute("SELECT problem,since,cause FROM model_problem WHERE id=1").fetchone()
    return Problem(row[0], row[1], row[2]) if row else None


def raised(database: sqlite3.Connection) -> Problem | None:
    row = database.execute(
        "SELECT problem,since,cause FROM model_problem WHERE id=1 AND raised=1"
    ).fetchone()
    return Problem(row[0], row[1], row[2]) if row else None


def held(database: sqlite3.Connection) -> int:
    return database.execute(
        "SELECT COUNT(*) FROM tasks WHERE status='waiting' AND wait_reason=? AND stop_requested=0",
        (MODEL,),
    ).fetchone()[0]


def works(database: sqlite3.Connection, *, now: float) -> None:
    """Every held run goes on, in the order it was held; cheap while there is no problem."""
    if problem(database) is None:
        return
    with transaction(database):
        database.execute("DELETE FROM model_problem")
        _release(database, "", now)


def try_again(database: sqlite3.Connection, *, now: float) -> None:
    """Once `TRY_EVERY` has gone by since the model was last tried, the held run waiting longest
    tries it again; with no held run left by then, the problem is let go."""
    found = problem(database)
    if found is None:
        if held(database):
            _release(database, "", now)
        return
    with transaction(database):
        tried = database.execute("SELECT tried_at FROM model_problem").fetchone()[0]
        if now - tried < TRY_EVERY:
            return
        oldest = database.execute(
            "SELECT id FROM tasks WHERE status='waiting' AND wait_reason=? AND stop_requested=0 "
            "ORDER BY updated_at,id LIMIT 1",
            (MODEL,),
        ).fetchone()
        if oldest is None:
            database.execute("DELETE FROM model_problem")
            return
        database.execute("UPDATE model_problem SET tried_at=?", (now,))
        _release(database, "AND id=?", now, oldest[0])


def _release(database: sqlite3.Connection, which: str, now: float, *args: object) -> None:
    database.execute(
        "UPDATE tasks SET status='ready',wait_reason=NULL,updated_at=?,"
        "queue_order=(SELECT COALESCE(MAX(queue_order),0)+1 FROM tasks) "
        f"WHERE status='waiting' AND wait_reason=? AND stop_requested=0 {which}",
        (now, MODEL, *args),
    )
