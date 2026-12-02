"""Runs of one routine never work at the same time, also when the user presses Try again on an
earlier run while a later one works (formal/routines, OneRunAtATime)."""

import sqlite3
from contextlib import closing

from atlas.store import routines, tasks
from atlas.store.db import connect
from tests.store.work_origins import NOW, run_of, saved_routine


def _admitted(database: sqlite3.Connection, routine: routines.Routine, at: float) -> tasks.Task:
    """A run of `routine` as the scheduler admits one at `at`: queued."""
    run = run_of(database, routine)
    database.execute(
        "INSERT INTO routine_runs VALUES (?,?,?,?,NULL)",
        (routine.id, run.id, at, f"scheduled:{at}"),
    )
    tasks.requeue(database, run, now=at)
    return run


def test_try_again_on_an_earlier_run_waits_while_a_later_one_works() -> None:
    with closing(connect()) as database:
        routine = saved_routine(database)
        earlier = _admitted(database, routine, NOW)
        # The user stops the earlier run on its card.
        tasks.stop(database, earlier.id, now=NOW + 1)
        # The next occurrence is admitted and taken up.
        later = _admitted(database, routine, NOW + 2)
        assert not routines.blocked(database, later.id, now=NOW + 3)
        assert tasks.claim(database, later.id, "engine", now=NOW + 3) is not None
        # The user's Try again on the earlier run's card.
        assert tasks.continue_task(database, earlier.id, now=NOW + 4)

        assert routines.blocked(database, earlier.id, now=NOW + 5)

        working = tasks.find(database, later.id)
        assert working is not None
        tasks.finish(database, working, "completed", now=NOW + 6)
        assert not routines.blocked(database, earlier.id, now=NOW + 7)


def test_a_later_run_a_restart_cut_off_holds_nothing_back() -> None:
    """The engine stopped while the later run worked: its lease runs out, and the earlier run,
    queued again by Try again, goes first, the later one waiting behind it."""
    with closing(connect()) as database:
        routine = saved_routine(database)
        earlier = _admitted(database, routine, NOW)
        tasks.stop(database, earlier.id, now=NOW + 1)
        later = _admitted(database, routine, NOW + 2)
        claimed = tasks.claim(database, later.id, "engine", now=NOW + 3)
        assert claimed is not None
        assert tasks.continue_task(database, earlier.id, now=NOW + 4)

        past_the_lease = claimed.lease_until + 1
        assert not routines.blocked(database, earlier.id, now=past_the_lease)
        assert routines.blocked(database, later.id, now=past_the_lease)
