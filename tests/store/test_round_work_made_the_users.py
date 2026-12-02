"""The user makes the Round's work theirs, kept on the work: Try again, Resume or Bring back on a
Round item's check (`next_checks.run_now`, `resume`) and their answer in one of its checks make
the item's later checks theirs; their edit of a routine the Round set up lets its runs read money
apps and changes nothing else of it; their Run now reads
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

import sqlite3
import uuid
from dataclasses import replace

import pytest

from atlas.store import (
    execution_cards,
    next_checks,
    open_item_routines,
    open_items,
    round_started,
    routines,
    task_directions,
    tasks,
)
from tests.store.test_round_started import check_fires, started_by_the_round
from tests.store.test_round_started import database as database
from tests.store.work_origins import NOW, run_of, saved_routine, scheduled_from


@pytest.mark.parametrize("press", ["try again", "resume", "answer"])
def test_the_users_press_or_answer_on_a_round_items_check_makes_its_later_checks_theirs(
    database: sqlite3.Connection, press: str
) -> None:
    wake_up, item_id = started_by_the_round(database)
    check = check_fires(database, item_id, wake_up)
    assert round_started.by_the_round(database, check)

    if press == "try again":  # Bring back on a stopped card runs the same look now.
        next_checks.run_now(database, item_id, "The user pressed Try again.", NOW)
    elif press == "resume":
        database.execute("UPDATE open_items SET monitoring='paused' WHERE id=?", (item_id,))
        next_checks.resume(database, item_id, NOW)
    else:
        task_directions.add_authority(database, check.id, "Yes, look in Brex.", now=NOW)

    assert not round_started.by_the_round(database, check_fires(database, item_id, check))


def ran(database: sqlite3.Connection, routine: routines.Routine, occurrence: str) -> tasks.Task:
    """A run of `routine`, as the scheduler records it (`scheduler._record_run`)."""
    run = run_of(database, routine)
    database.execute(
        "INSERT INTO routine_runs VALUES (?,?,?,?,NULL)", (routine.id, run.id, NOW, occurrence)
    )
    round_started.admitted(database, run.id)
    return run


def test_a_routine_the_round_set_up_is_the_rounds_until_the_user_edits_it(
    database: sqlite3.Connection,
) -> None:
    routine = scheduled_from(database, started_by_the_round(database)[0], "Read Brex's spend")
    users = saved_routine(database)

    assert round_started.by_the_round(database, ran(database, routine, "scheduled:1"))
    assert not round_started.by_the_round(
        database, ran(database, routine, "manual:" + uuid.uuid4().hex)
    )
    assert not round_started.by_the_round(database, ran(database, users, "scheduled:1"))

    round_started.routine_adopted(database, routine.id)

    assert not round_started.by_the_round(database, ran(database, routine, "scheduled:2"))


def test_editing_a_round_routine_changes_nothing_else_of_it(database: sqlite3.Connection) -> None:
    wake_up, item_id = started_by_the_round(database)
    routine = scheduled_from(database, wake_up, "Read Brex's spend")
    open_item_routines.tie(database, item_id, routine.id, NOW)
    made = routines.made_by(database, routine.id)

    round_started.routine_adopted(database, routine.id)
    run = ran(database, routine, "scheduled:1")

    # Its origin and the task it continues stay Atlas's, so its runs keep Auto Review's "Atlas
    # started this" posture (`Run.atlas_own`) ...
    assert routines.made_by(database, routine.id) == made
    assert made is not None and made.origin == "atlas_initiated"
    assert made.continues_task_id == wake_up.id
    assert execution_cards.atlas_initiated(database, run.id)
    # ... and it still stops when its Open item closes.
    item = open_items.get(database, item_id)
    assert item is not None
    paid = replace(item, status="fulfilled")
    stopped = open_item_routines.stop_for(database, paid, wake_up, NOW)
    assert [each.routine_id for each in stopped] == [routine.id]
