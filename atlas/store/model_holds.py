"""Work held while Atlas's AI model can't be called for anyone (its key missing or refused, its
account out of credit)."""

import json
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from typing import Final, Literal

from atlas.store import tasks, waits
from atlas.store.db import transaction

MODEL: Final = "model"
ALLOWANCE_USED_UP: Final = "the free week's Model allowance is used up"
TRY_EVERY = 60.0
TRY_MAX = 3600.0
# Fallback window to clear an un-dated plan limit when no tasks remain waiting on it.
PLAN_LIMIT_FALLBACK_CLEAR = 30 * 60.0


def retry_delay(elapsed: float) -> float:
    """Seconds to wait before the next probe given how long the problem has already lasted:
    starts at `TRY_EVERY` (60 s), widens exponentially as the outage persists, and caps at
    `TRY_MAX` (1 h)."""
    return min(TRY_MAX, max(TRY_EVERY, elapsed * 2.0))


type ModelProblemKind = Literal[
    "no_model",
    "plan_limit",
    "spend_limit",
    "subscription_auth",
    "key_refused",
    "allowance_used",
    "model_error",
]


@dataclass(frozen=True)
class Problem:
    words: str
    since: float
    cause: str | None
    kind: ModelProblemKind | None = None
    resets_at: float | None = None

    @property
    def allowance_used(self) -> bool:
        return self.cause == ALLOWANCE_USED_UP or self.kind == "allowance_used"


def hold(
    database: sqlite3.Connection,
    task: tasks.Task,
    words: str,
    *,
    cause: str,
    now: float,
    raises: bool,
    kind: ModelProblemKind | None = None,
    resets_at: float | None = None,
) -> None:
    with transaction(database):
        tasks.pause(database, task, MODEL)
        noted(
            database,
            words,
            cause=cause,
            now=now,
            raises=raises,
            kind=kind,
            resets_at=resets_at,
        )


def noted(
    database: sqlite3.Connection,
    words: str,
    *,
    cause: str,
    now: float,
    raises: bool,
    kind: ModelProblemKind | None = None,
    resets_at: float | None = None,
) -> None:
    """Kept from its first sighting until the model works; raised when `raises`, or when first met
    `TRY_EVERY` seconds or more before `now`, and raised until it is cleared."""
    with transaction(database):
        database.execute(
            "INSERT INTO model_problem(id,problem,cause,since,tried_at,raised,kind,resets_at) "
            "VALUES(1,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET problem=excluded.problem,cause=excluded.cause,"
            "tried_at=excluded.tried_at,"
            "kind=excluded.kind,"
            "resets_at=excluded.resets_at,"
            "raised=MAX(model_problem.raised,excluded.raised,excluded.tried_at>=since+?)",
            (words, cause, now, now, int(raises), kind, resets_at, TRY_EVERY),
        )


def problem(database: sqlite3.Connection) -> Problem | None:
    row = database.execute(
        "SELECT problem,since,cause,kind,resets_at FROM model_problem WHERE id=1"
    ).fetchone()
    return Problem(row[0], row[1], row[2], row[3], row[4]) if row else None


def raised(database: sqlite3.Connection, *, now: float | None = None) -> Problem | None:
    row = database.execute(
        "SELECT problem,since,cause,kind,resets_at FROM model_problem WHERE id=1 AND raised=1"
    ).fetchone()
    if row is None:
        return None
    found = Problem(row[0], row[1], row[2], row[3], row[4])
    if (
        now is not None
        and found.kind in ("plan_limit", "spend_limit")
        and found.resets_at is not None
        and now >= found.resets_at
    ):
        return None
    return found


def _clear_expired(database: sqlite3.Connection, *, now: float) -> bool:
    """Clears a recorded `plan_limit` or `spend_limit` blocker once its reset time has passed."""
    found = problem(database)
    if found is None or found.kind not in ("plan_limit", "spend_limit"):
        return False
    if found.resets_at is not None and now >= found.resets_at:
        with transaction(database):
            database.execute("DELETE FROM model_problem")
            if held(database):
                _release(database, "", now)
        return True
    return False


def held(database: sqlite3.Connection) -> int:
    return database.execute(
        "SELECT COUNT(*) FROM tasks WHERE status='waiting' AND wait_reason=? AND stop_requested=0",
        (MODEL,),
    ).fetchone()[0]


def _plan_limit_waiting(database: sqlite3.Connection) -> int:
    return database.execute(
        "SELECT COUNT(*) FROM tasks WHERE status='waiting' AND wait_reason=? AND stop_requested=0",
        (waits.PLAN_LIMIT,),
    ).fetchone()[0]


def release_held(database: sqlite3.Connection, *, now: float) -> None:
    """Release tasks paused on `wait_reason='model'` without clearing `model_problem` or
    `plan-limit` waits."""
    if not held(database):
        return
    with transaction(database):
        _release(database, "", now)


def release_plan_limit_waits(
    database: sqlite3.Connection, *, now: float, keep: Collection[str] = ()
) -> None:
    """Release tasks waiting on `plan-limit` except `keep`, without clearing `model_problem`."""
    if not _plan_limit_waiting(database):
        return
    with transaction(database):
        _release_plan_limit(database, now=now, keep=keep)


def works(
    database: sqlite3.Connection,
    *,
    now: float,
    release_plan_limit: bool = False,
    keep: Collection[str] = (),
) -> None:
    """Every held run goes on, in the order it was held; cheap while there is no problem. With
    `release_plan_limit`, what waits on a plan's limit too, but for the tasks `keep`."""
    has_problem = problem(database) is not None
    has_held = held(database) > 0
    if (
        not has_problem
        and not has_held
        and not (release_plan_limit and _plan_limit_waiting(database))
    ):
        return
    with transaction(database):
        if has_problem:
            database.execute("DELETE FROM model_problem")
        if has_problem or has_held:
            _release(database, "", now)
        if release_plan_limit:
            _release_plan_limit(database, now=now, keep=keep)


def _release_plan_limit(
    database: sqlite3.Connection, *, now: float, keep: Collection[str] = ()
) -> None:
    kept = json.dumps(sorted(keep))
    database.execute(
        "DELETE FROM task_retries WHERE task_id IN "
        "(SELECT id FROM tasks WHERE status='waiting' "
        "AND wait_reason=? AND stop_requested=0) "
        "AND task_id NOT IN (SELECT value FROM json_each(?))",
        (waits.PLAN_LIMIT, kept),
    )
    database.execute(
        "UPDATE tasks SET status='ready',wait_reason=NULL,updated_at=?,"
        "queue_order=(SELECT COALESCE(MAX(queue_order),0)+1 FROM tasks) "
        "WHERE status='waiting' AND wait_reason=? AND stop_requested=0 "
        "AND id NOT IN (SELECT value FROM json_each(?))",
        (now, waits.PLAN_LIMIT, kept),
    )


def try_again(database: sqlite3.Connection, *, now: float) -> None:
    """Once the backoff delay (`retry_delay`) has gone by since the model was last tried, the held
    run waiting longest tries it again; with no held run left by then, the problem is let go."""
    if _clear_expired(database, now=now):
        return
    found = problem(database)
    if found is None:
        if held(database):
            _release(database, "", now)
        return
    if found.kind in ("subscription_auth", "spend_limit"):
        return
    if found.kind == "plan_limit":
        if (
            found.resets_at is None
            and now - found.since >= PLAN_LIMIT_FALLBACK_CLEAR
            and _plan_limit_waiting(database) == 0
        ):
            with transaction(database):
                database.execute("DELETE FROM model_problem")
        return
    _try_release_oldest(database, now=now)


def _try_release_oldest(database: sqlite3.Connection, *, now: float) -> None:
    with transaction(database):
        since, tried = database.execute("SELECT since,tried_at FROM model_problem").fetchone()
        if now - tried < retry_delay(tried - since):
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
