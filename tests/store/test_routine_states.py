"""A routine's state is written in one place (`atlas.store.routine_states`): stopping, pausing and
resuming it, and an Open item's own pause, stop and Resume of its check, leave every store a
routine's state lives in agreeing, so a stopped routine never runs again, a routine shown paused
never runs, and Resume carries on
(docs/adr/2026-11-10-every-lifecycle-is-declared-once.md)."""

import sqlite3
import uuid
from contextlib import closing
from dataclasses import replace

from atlas.store import (
    next_checks,
    open_item_checks,
    open_item_routines,
    open_items,
    routine_automation,
    routine_recovery,
    routine_states,
    routines,
    stuck_cards,
    tasks,
)
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked, run_of, scheduled_from

GOAL = {
    "goal_key": "acme-contract",
    "text": "Get Acme's signed contract.",
    "done_when": "The signed contract is in.",
    "next": "Look for the contract.",
    "waiting_on": "them",
    "check_at": NOW + 3600,
}


def _item(database: sqlite3.Connection, task: tasks.Task) -> open_items.Item:
    return open_items.add(
        database,
        dict(GOAL),
        evidence="The user asked Atlas to follow it.",
        task_id=task.id,
        now=NOW,
    )


def _run(database: sqlite3.Connection, routine: routines.Routine) -> tasks.Task:
    """A run of `routine` as the scheduler records one, running."""
    task = run_of(database, routine, check=True)
    database.execute(
        "INSERT INTO routine_runs VALUES (?,?,?,?,NULL)",
        (routine.id, task.id, NOW, "manual:" + uuid.uuid4().hex),
    )
    return task


def _an_hour_on(schedule: str, zone: str, now: float) -> float:
    return NOW + 3600


def _state(database: sqlite3.Connection, routine_id: str) -> str:
    found = routine_automation.find(database, routine_id)
    assert found is not None
    return found.state


def test_resume_after_the_user_stopped_an_old_check_keeps_its_item_followed_by_its_next_check() -> (
    None
):
    """A check routine's run of the release before, still in flight: the user's Stop pauses its
    item, and Resume follows the item again by its Next check, its routine left switched off."""
    with closing(connect()) as database:
        asking = asked(database, "Follow Acme's contract")
        item = _item(database, asking)
        check = scheduled_from(database, asking)
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision) VALUES(?,?,?)",
            (item.id, check.id, item.revision),
        )
        run = _run(database, check)

        # The user's Stop on the check's run (`task.stop`).
        next_checks.stopped_by_user(database, tasks.stop(database, run.id, now=NOW + 1), NOW + 1)
        next_checks.resume(database, item.id, NOW + 2)
        # Every pass of Atlas's own work keeps items in step with their checks' goals.
        open_item_checks.align_controls(database, NOW + 3)

        followed = open_items.get(database, item.id)
        assert followed is not None and followed.monitoring == "active"
        assert followed.check_at == NOW + 2
        resumed = routines.find(database, check.id)
        assert resumed is not None and not resumed.enabled
        assert _state(database, check.id) == "active"


def test_a_check_the_user_stopped_reads_as_paused_everywhere() -> None:
    with closing(connect()) as database:
        asking = asked(database, "Follow Acme's contract")
        item = _item(database, asking)
        check = scheduled_from(database, asking)
        database.execute(
            "INSERT INTO open_item_checks(item_id,routine_id,item_revision) VALUES(?,?,?)",
            (item.id, check.id, item.revision),
        )
        run = _run(database, check)

        # The user's Stop on the check's run (`task.stop`).
        next_checks.stopped_by_user(database, tasks.stop(database, run.id, now=NOW + 1), NOW + 1)

        paused = open_items.get(database, item.id)
        assert paused is not None and paused.monitoring == "paused"
        assert _state(database, check.id) == "paused"
        # A ready run of a paused routine waits for Resume (`routines.blocked`).
        later = _run(database, check)
        tasks.requeue(database, later, now=NOW + 2)
        assert routines.blocked(database, later.id, now=NOW)


def test_closing_an_item_from_its_routines_own_run_stops_that_routines_other_runs() -> None:
    with closing(connect()) as database:
        asking = asked(database, "Follow Acme's contract")
        item = _item(database, asking)
        follow_up = scheduled_from(database, asking)
        open_item_routines.tie(database, item.id, follow_up.id, NOW)
        closing_run = _run(database, follow_up)
        queued = _run(database, follow_up)
        tasks.requeue(database, queued, now=NOW)

        stopped = open_item_routines.stop_for(
            database, replace(item, status="dropped"), closing_run, NOW + 1
        )

        assert [each.task_ids for each in stopped] == [[queued.id]]
        assert _state(database, follow_up.id) == "stopped"
        left = tasks.find(database, queued.id)
        assert left is not None and left.status == "stopped"
        # Try again can't carry the stopped run on: its routine was stopped.
        assert not stuck_cards.carries_on(database, queued.id)
        # The run that closed the item carries on, and isn't held once given back.
        kept = tasks.find(database, closing_run.id)
        assert kept is not None and kept.status == "running"
        tasks.requeue(database, kept, now=NOW + 2)
        assert not routines.blocked(database, closing_run.id, now=NOW)
        given_back = tasks.claim(database, closing_run.id, "engine", now=NOW + 2)
        assert given_back is not None
        tasks.finish(database, given_back, "completed", now=NOW + 2, result="Closed it.")
        # Any other run of the stopped routine that comes to be ready stays held.
        later = _run(database, follow_up)
        tasks.requeue(database, later, now=NOW + 3)
        assert routines.blocked(database, later.id, now=NOW)


def test_a_ready_run_of_a_routine_past_its_end_stays_held() -> None:
    with closing(connect()) as database:
        follow_up = scheduled_from(database, asked(database, "Follow Acme's contract"))
        database.execute("UPDATE routines SET ends_at=? WHERE id=?", (NOW + 10, follow_up.id))
        _run(database, follow_up)

        routine_recovery.expire(database, NOW + 10)

        assert _state(database, follow_up.id) == "expired"
        later = _run(database, follow_up)
        tasks.requeue(database, later, now=NOW + 11)
        assert routines.blocked(database, later.id, now=NOW)


def test_a_stop_pause_and_resume_leave_every_store_agreeing() -> None:
    with closing(connect()) as database:
        asking = asked(database, "Follow Acme's contract")
        follow_up = scheduled_from(database, asking)

        routine_automation.pause_tree(database, follow_up.id, NOW + 1)
        paused = routines.find(database, follow_up.id)
        assert paused is not None and not paused.enabled
        assert _state(database, follow_up.id) == "paused"

        routine_automation.resume_tree(database, follow_up.id, NOW + 2, _an_hour_on)
        resumed = routines.find(database, follow_up.id)
        assert resumed is not None and resumed.enabled
        assert _state(database, follow_up.id) == "active"
        assert not routine_automation.blocked_by_origin(database, follow_up.id)

        routine_automation.stop_tree(database, follow_up.id, NOW + 3)
        stopped = routines.find(database, follow_up.id)
        assert stopped is not None and not stopped.enabled and stopped.next_at is None
        assert _state(database, follow_up.id) == "stopped"
        # A stopped goal stays stopped: Resume leaves it so.
        routine_automation.resume_tree(database, follow_up.id, NOW + 4, _an_hour_on)
        assert _state(database, follow_up.id) == "stopped"


def test_the_run_that_closed_its_routines_item_keeps_try_again_and_continue() -> None:
    with closing(connect()) as database:
        asking = asked(database, "Follow Acme's contract")
        item = _item(database, asking)
        follow_up = scheduled_from(database, asking)
        open_item_routines.tie(database, item.id, follow_up.id, NOW)
        closing_run = _run(database, follow_up)
        open_item_routines.stop_for(database, replace(item, status="dropped"), closing_run, NOW + 1)

        # The run fails after closing the item, and its card is stuck with Try again.
        tasks.finish(database, closing_run, "failed", now=NOW + 2, result="Lost the mailbox.")
        assert stuck_cards.stuck(database, closing_run.id, "It lost the mailbox.", now=NOW + 2)

        assert stuck_cards.carries_on(database, closing_run.id)
        assert tasks.continue_task(database, closing_run.id, now=NOW + 3)
        assert routine_states.run_fence(database, closing_run.id) is None
        # Any other run of the stopped routine stays fenced.
        later = _run(database, follow_up)
        assert routine_states.run_fence(database, later.id) == "stopped"


def test_resume_brings_back_only_the_work_its_pause_held() -> None:
    with closing(connect()) as database:
        follow_up = scheduled_from(database, asked(database, "Follow Acme's contract"))
        run = _run(database, follow_up)
        routine_automation.pause_tree(database, follow_up.id, NOW + 1)
        held = tasks.find(database, run.id)
        assert held is not None and held.status == "stopped"

        # Try again on its stuck card carries the run on, and it completes while paused.
        assert tasks.continue_task(database, run.id, now=NOW + 2)
        again = tasks.claim(database, run.id, "engine", now=NOW + 2)
        assert again is not None
        tasks.finish(database, again, "completed", now=NOW + 3, result="Updated the deal.")

        routine_automation.resume_tree(database, follow_up.id, NOW + 4, _an_hour_on)

        done = tasks.find(database, run.id)
        assert done is not None and done.status == "completed"
