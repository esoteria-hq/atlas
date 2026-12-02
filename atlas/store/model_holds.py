"""Work held while Atlas's AI model can't be called for anyone (its key missing or refused, its
account out of credit). That is the server's problem, never one run's: a run that meets it waits
(`MODEL`, held, `waits.WAIT_MEANINGS`) instead of failing, with no card or notice of its own, and
the problem is kept once: in the user's words for the health line (`model.health`), and its cause
in the server's words, which only Esoteria's Slack hears (the builder reads it as root,
`atlas.builder.builder.Builder`) from the first sighting. The user's line says it only once it is
raised: at once when a run the user started met it, else once a model call fails `TRY_EVERY`
seconds or more after it was first met, so Slack can hear it up to a minute before the user does
(one failed background call is no outage). Every `TRY_EVERY` seconds the held run waiting longest
tries the model again; the first model call that works lets every held run go on and clears the
problem, raised or not (live 2026-10-25: a missing key made a stuck card of each of ~1,450
runs).

An invited guest whose Free week's Model allowance is used up is held the same way, by a cause of
its own (`ALLOWANCE_USED_UP`): the builder tells Esoteria's Slack of it once per guest itself, and
the user's line says how to carry on."""

import sqlite3
from dataclasses import dataclass
from typing import Final

from atlas.store import tasks
from atlas.store.db import transaction

MODEL: Final = "model"
# The cause kept while the builder says this profile's Model allowance is used up
# (`config.model_allowance_used_up`): one profile's, never the server's.
ALLOWANCE_USED_UP: Final = "the free week's Model allowance is used up"
TRY_EVERY = 60.0


@dataclass(frozen=True)
class Problem:
    """Why the model can't be called, in words fit for the user, and since when; `cause` is why in
    the server's words (the API and its key or account), never shown to the user, None on a
    problem an older release kept."""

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
    """The run of `task` met the problem: its task waits for the model, and the problem is kept
    (`noted`)."""
    with transaction(database):
        tasks.pause(database, task, MODEL)
        noted(database, words, cause=cause, now=now, raises=raises)


def noted(
    database: sqlite3.Connection, words: str, *, cause: str, now: float, raises: bool
) -> None:
    """A run met the problem: it is kept, since its first time, until the model works. It is
    raised for the health line when `raises` (a run the user started), or when it was first met
    `TRY_EVERY` seconds or more before `now`, and stays raised until it is cleared. A Compose press
    notes it without waiting: nothing could show its late answer."""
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
    """The problem from its first sighting, raised or not: what Esoteria's Slack hears through the
    builder, which reads it from a profile's database without migrating it."""
    row = database.execute("SELECT problem,since,cause FROM model_problem WHERE id=1").fetchone()
    return Problem(row[0], row[1], row[2]) if row else None


def raised(database: sqlite3.Connection) -> Problem | None:
    """The problem once raised, which the user's health line says (`model.health`)."""
    row = database.execute(
        "SELECT problem,since,cause FROM model_problem WHERE id=1 AND raised=1"
    ).fetchone()
    return Problem(row[0], row[1], row[2]) if row else None


def held(database: sqlite3.Connection) -> int:
    """How many tasks wait for the model."""
    return database.execute(
        "SELECT COUNT(*) FROM tasks WHERE status='waiting' AND wait_reason=? AND stop_requested=0",
        (MODEL,),
    ).fetchone()[0]


def works(database: sqlite3.Connection, *, now: float) -> None:
    """A model call worked, or the model the user chose in Settings › Model answered its check:
    the problem is over and every held run goes on, in the order it was held. Cheap while there
    is no problem, as it runs after every model call."""
    if problem(database) is None:
        return
    with transaction(database):
        database.execute("DELETE FROM model_problem")
        _release(database, "", now)


def try_again(database: sqlite3.Connection, *, now: float) -> None:
    """Each pass: once `TRY_EVERY` has gone by since the model was last tried, the held run
    waiting longest tries it again. With no held run left by then, the problem is let go, so the
    next run finds out afresh; until then the health line still says it (a Compose press holds
    nothing, and its pill's Open Atlas shows the window). With no problem kept, work still held
    goes on: its run was held while still going and ended after a call that worked cleared the
    problem (`works` lets go only work already waiting)."""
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
