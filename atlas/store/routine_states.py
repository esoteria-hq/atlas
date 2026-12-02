"""A routine's state, written in one place. It lives in three stores: `routines.enabled` and
`next_at` (whether the scheduler starts it, and when), `routine_automation.state` (the goal of a
routine Atlas made, `lifecycles.ROUTINE_AUTOMATION`) and `routine_controls` (the fence the user's
Pause or Stop puts on its runs, `lifecycles.ROUTINE_CONTROLS`). Each change here writes all three
in the caller's transaction, so no reader finds a routine stopped in one and running in another
(docs/adr/2026-11-10-every-lifecycle-is-declared-once.md). Its runs are the caller's
(`routine_automation`'s trees)."""

import sqlite3
from collections.abc import Collection

from atlas.store.lifecycles import ROUTINE_AUTOMATION, ROUTINE_CONTROLS, RoutineFence


def run_fence_sql(task: str) -> str:
    """SQL for the fence holding the run `task` names (a column such as `t.id`, or `?`):
    'paused', 'stopped', or NULL for none. A Stop never holds the run that ended its own routine
    (`stop`'s `keeping`). The one answer `run_fence`, `routines.blocked`, `tasks.queued_count`,
    Continue and Try again read."""
    return (
        "(SELECT c.state FROM routine_runs own JOIN routine_controls c "
        f"ON c.routine_id=own.routine_id WHERE own.task_id={task} "
        "AND NOT (c.state='stopped' AND EXISTS (SELECT 1 FROM routine_stopped_by_its_run k "
        "WHERE k.routine_id=own.routine_id AND k.task_id=own.task_id)) "
        "ORDER BY c.state='stopped' DESC LIMIT 1)"
    )


def run_fence(database: sqlite3.Connection, task_id: str) -> RoutineFence | None:
    """The fence holding `task_id`'s run (`run_fence_sql`): its routine paused or stopped, or
    None when nothing holds it."""
    return database.execute(f"SELECT {run_fence_sql('?')}", (task_id,)).fetchone()[0]


def fence(database: sqlite3.Connection, routine_id: str, state: RoutineFence) -> RoutineFence:
    """Fence the routine's runs `state`, and return its fence: a Pause never loosens a Stop."""
    database.execute(
        "INSERT INTO routine_controls VALUES(?,?) ON CONFLICT(routine_id) DO NOTHING",
        (routine_id, state),
    )
    ROUTINE_CONTROLS.move(database, routine_id, state, sources=ROUTINE_CONTROLS.sources(state))
    return database.execute(
        "SELECT state FROM routine_controls WHERE routine_id=?", (routine_id,)
    ).fetchone()[0]


def stop(database: sqlite3.Connection, routine_id: str, *, keeping: Collection[str] = ()) -> None:
    """The routine stops: its runs fenced, its goal stopped, and it starts no more runs. Its run
    among `keeping` (the one ending its own routine) is recorded as the one the Stop lets go on
    (`routines.blocked`); a Stop with none takes back any earlier one's."""
    fence(database, routine_id, "stopped")
    database.execute("DELETE FROM routine_stopped_by_its_run WHERE routine_id=?", (routine_id,))
    if keeping:
        marks = ",".join("?" * len(keeping))
        database.execute(
            "INSERT INTO routine_stopped_by_its_run SELECT routine_id,task_id FROM routine_runs "
            f"WHERE routine_id=? AND task_id IN ({marks}) ORDER BY rowid LIMIT 1",
            (routine_id, *keeping),
        )
    ROUTINE_AUTOMATION.move(database, routine_id, "stopped")
    database.execute(
        "UPDATE routines SET enabled=0,next_at=NULL,revision=revision+1 WHERE id=?", (routine_id,)
    )


def pause(database: sqlite3.Connection, routine_id: str) -> bool:
    """The routine pauses: its runs fenced and a live goal paused, which also switches it off.
    False, changing nothing, once it was stopped."""
    if fence(database, routine_id, "paused") == "stopped":
        return False
    if ROUTINE_AUTOMATION.move(
        database, routine_id, "paused", sources=ROUTINE_AUTOMATION.group("live")
    ):
        database.execute(
            "UPDATE routines SET enabled=0,revision=revision+1 WHERE id=?", (routine_id,)
        )
    return True


def lift_pause(database: sqlite3.Connection, routine_id: str) -> None:
    """The user's Resume takes the Pause off the routine's runs, never a Stop."""
    database.execute(
        "DELETE FROM routine_controls WHERE routine_id=? AND state='paused'", (routine_id,)
    )


def resume(
    database: sqlite3.Connection, routine_id: str, *, next_at: float | None, expired: bool
) -> bool:
    """A paused goal goes on, its next run at `next_at`, or ends as `expired` when nothing is left
    to run it for. False, changing nothing, when its goal wasn't paused."""
    if not ROUTINE_AUTOMATION.move(
        database, routine_id, "expired" if expired else "active", sources=("paused",)
    ):
        return False
    database.execute(
        "UPDATE routines SET enabled=?,next_at=?,revision=revision+1 WHERE id=?",
        (not expired and next_at is not None, None if expired else next_at, routine_id),
    )
    return True


def switched_on(database: sqlite3.Connection, routine_id: str) -> None:
    """The user switched their own routine on again: a Stop of it no longer fences its runs. A goal
    Atlas made stays stopped until the user gives it a new one (`renewed`)."""
    database.execute(
        "DELETE FROM routine_controls WHERE routine_id=? AND state='stopped'", (routine_id,)
    )


def renewed(database: sqlite3.Connection, routine_id: str) -> None:
    """The user's new direction for the goal (a new goal saved, or an Open item they resumed): no
    Pause or Stop of the old one fences its runs."""
    database.execute("DELETE FROM routine_controls WHERE routine_id=?", (routine_id,))


def expired(database: sqlite3.Connection, routine_id: str) -> None:
    """The goal Atlas stopped at its end date ends as expired; the Stop keeps fencing its runs."""
    ROUTINE_AUTOMATION.move(database, routine_id, "expired", sources=("active", "stopped"))


def hold(database: sqlite3.Connection, routine_id: str, state: RoutineFence) -> None:
    """An Open item's check pauses or stops with its item (the user's Stop of a check's run, Pause
    or Stop tracking, the item no longer followed): its runs fenced, its goal held and the check
    switched off. A check the user stopped stays stopped when its item only pauses."""
    if fence(database, routine_id, state) == state:
        ROUTINE_AUTOMATION.move(database, routine_id, state)
    database.execute("UPDATE routines SET enabled=0,next_at=NULL WHERE id=?", (routine_id,))


def follow(database: sqlite3.Connection, routine_id: str, state: str) -> None:
    """An Open item's check takes its item's state (`open_items_control`): `active` or
    `completed` as it is, `paused` or `stopped` held with it (`hold`, which also switches it off).
    Going active lifts the fence its item's hold put on its runs: the caller has already brought
    the item in step with its check (`open_item_checks.align_controls`), so an item still active
    is one no Pause or Stop holds. ValueError for any other state."""
    if state in ("paused", "stopped"):
        hold(database, routine_id, "paused" if state == "paused" else "stopped")
    elif state == "active":
        renewed(database, routine_id)
        ROUTINE_AUTOMATION.move(database, routine_id, "active")
    elif state == "completed":
        ROUTINE_AUTOMATION.move(database, routine_id, "completed")
    else:
        raise ValueError(f"An Open item's check has no state {state!r}.")
