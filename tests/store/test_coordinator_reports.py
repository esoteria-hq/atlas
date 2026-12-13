"""The reports waiting for the Coordinator: a run claims a bounded batch of them and
holds them while going, a decided report that later sticks or fails waits for a decision again,
and a card it dropped costs the delivery pass nothing."""

import sqlite3
import uuid
from contextlib import closing

import pytest

from atlas.store import (
    coordinator_reports,
    execution_cards,
    financial,
    routine_stuck,
    sessions,
    tasks,
)
from atlas.store.db import connect
from tests.store.work_origins import NOW, saved_routine


def _routine_run(database: sqlite3.Connection) -> str:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="job", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Review"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Review the pipeline",
        trigger="job",
        toolset="routine",
        owner="engine",
        now=NOW,
        subagent_type="routineRun",
    )
    routine = saved_routine(database)
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
        "origin_id) VALUES(?,?,'Pipeline review',?,'routine',?)",
        (task.id, routine.id, NOW, routine.id),
    )
    database.execute(
        "UPDATE tasks SET status='completed',result='Three quiet deals.' WHERE id=?", (task.id,)
    )
    return task.id


def test_background_work_waits_for_a_decision_even_before_its_report_is_recorded() -> None:
    with closing(connect()) as database:
        task_id = _routine_run(database)
        execution_cards.communicate(
            database,
            task_id,
            title="Order ready",
            text="The customer confirmed an additional order.",
            category="grow",
            reason="The order adds income when delivered.",
            quiet=False,
        )

        assert coordinator_reports.holds(database, task_id)
        assert financial.due(database, NOW) == []
        coordinator_reports.report(database, task_id, "done", NOW)
        assert coordinator_reports.holds(database, task_id)
        coordinator_reports.decide(database, task_id, "show", "", NOW)
        assert not coordinator_reports.holds(database, task_id)
        assert financial.due(database, NOW) == []
        assert execution_cards.surface(database, task_id, NOW)
        assert [request["card_id"] for request in financial.due(database, NOW)] == [task_id]


def test_a_coordinator_run_claims_at_most_twenty_reports_the_rest_wait() -> None:
    with closing(connect()) as database:
        runs = [_routine_run(database) for _ in range(25)]
        for number, task_id in enumerate(runs):
            coordinator_reports.report(database, task_id, "done", NOW + number)

        reports = coordinator_reports.waiting_reports(database)

        assert [each.task_id for each in reports] == runs[:20]
        assert [each.number for each in reports] == list(range(1, 21))


def _coordinator_run(database: sqlite3.Connection, wait: str) -> str:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="job", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Decide"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Background work to decide",
        trigger="job",
        toolset="coordinator",
        owner="engine",
        now=NOW,
    )
    coordinator_reports.report(database, _routine_run(database), "done", NOW)
    coordinator_reports.claim(database, task.id, coordinator_reports.waiting_reports(database))
    database.execute("UPDATE tasks SET status='waiting',wait_reason=? WHERE id=?", (wait, task.id))
    return task.id


_ENDING_BY_THEMSELVES = (
    "children command capacity provider routine-retry checkpoint mailboxes model"
)


@pytest.mark.parametrize("wait", _ENDING_BY_THEMSELVES.split())
def test_a_coordinator_run_in_a_wait_that_ends_by_itself_is_still_going(wait: str) -> None:
    with closing(connect()) as database:
        coordinator_id = _coordinator_run(database, wait)

        assert coordinator_reports.working(database)
        assert coordinator_reports.paused(database) == []
        assert coordinator_reports.ended(database) == []
        assert coordinator_reports.undecided(database, coordinator_id) != []


@pytest.mark.parametrize("wait", ["provider-exhausted", "stalled", "context", "iterations"])
def test_a_coordinator_run_waiting_on_the_user_has_ended(wait: str) -> None:
    with closing(connect()) as database:
        coordinator_id = _coordinator_run(database, wait)

        assert not coordinator_reports.working(database)
        assert coordinator_reports.paused(database) == [coordinator_id]
        assert coordinator_reports.ended(database) == [(coordinator_id, "waiting")]


def test_a_round_waiting_on_a_child_stuck_in_user_wait_does_not_block_coordinator() -> None:
    with closing(connect()) as database:
        parent_session = uuid.uuid4().hex
        sessions.create_session(
            database, parent_session, source="round", model="gpt-6-luna", now=NOW
        )
        parent_msg = sessions.add_message(
            database, parent_session, sessions.Message("user", "Round"), now=NOW
        )
        round_task = tasks.begin(
            database,
            session_id=parent_session,
            message_id=parent_msg,
            instruction="Hourly round",
            trigger="round",
            toolset="round",
            owner="engine",
            now=NOW,
        )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='children' WHERE id=?",
            (round_task.id,),
        )
        child_session = uuid.uuid4().hex
        sessions.create_session(database, child_session, source="job", model="gpt-6-luna", now=NOW)
        child_msg = sessions.add_message(
            database, child_session, sessions.Message("user", "Subagent"), now=NOW
        )
        child = tasks.begin(
            database,
            session_id=child_session,
            message_id=child_msg,
            instruction="Check activity",
            trigger="job",
            toolset="child",
            owner="engine",
            now=NOW,
            parent_id=round_task.id,
            subagent_type="executor",
        )
        assert coordinator_reports.working(database)

        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='reconciliation' WHERE id=?",
            (child.id,),
        )
        assert not coordinator_reports.working(database)

        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='command' WHERE id=?",
            (child.id,),
        )
        assert coordinator_reports.working(database)


def test_a_shown_run_that_later_fails_or_sticks_waits_for_the_coordinator_again() -> None:
    blocker = routine_stuck.Stuck("Atlas couldn't finish this.", "try_again", None)
    signed_out = routine_stuck.Stuck("HubSpot refused Atlas's sign-in.", "take_over", None)
    with closing(connect()) as database:
        failing, sticking = _routine_run(database), _routine_run(database)
        for task_id in (failing, sticking):
            coordinator_reports.report(database, task_id, "done", NOW)
            coordinator_reports.decide(database, task_id, "show", "", NOW + 1)

        coordinator_reports.failed(database, failing, blocker, NOW + 2)
        coordinator_reports.stuck(database, sticking, signed_out, NOW + 3)

        assert [
            (each.task_id, each.status) for each in coordinator_reports.waiting_reports(database)
        ] == [(failing, "failed"), (sticking, "stuck")]
        assert coordinator_reports.blocker(database, failing) == blocker
        assert coordinator_reports.blocker(database, sticking) == signed_out


def test_an_undecided_report_that_sticks_keeps_its_place_and_its_coordinator_run() -> None:
    blocker = routine_stuck.Stuck("HubSpot refused Atlas's sign-in.", "take_over", None)
    with closing(connect()) as database:
        first, second = _routine_run(database), _routine_run(database)
        coordinator_reports.report(database, first, "done", NOW)
        coordinator_reports.report(database, second, "done", NOW + 1)

        coordinator_reports.stuck(database, first, blocker, NOW + 2)
        waiting = coordinator_reports.waiting_reports(database)
        assert [(each.task_id, each.status) for each in waiting] == [
            (first, "stuck"),
            (second, "done"),
        ]

        coordinator = _routine_run(database)
        coordinator_reports.claim(database, coordinator, waiting)
        coordinator_reports.stuck(database, second, blocker, NOW + 3)
        assert coordinator_reports.claimed(database, coordinator, 2) == coordinator_reports.Report(
            second, "stuck", 2
        )


def _statements(database: sqlite3.Connection, now: float) -> int:
    ran: list[str] = []
    database.set_trace_callback(ran.append)
    try:
        execution_cards.deliver_due(database, now)
    finally:
        database.set_trace_callback(None)
    return len(ran)


def test_a_card_the_coordinator_dropped_costs_each_delivery_pass_nothing() -> None:
    with closing(connect()) as database:
        nothing = _statements(database, NOW)
        dropped = _routine_run(database)
        coordinator_reports.report(database, dropped, "done", NOW)
        coordinator_reports.decide(database, dropped, "drop", "Same as last week.", NOW)

        assert _statements(database, NOW + 10) == nothing
        card = execution_cards.find(database, dropped)
        assert card is not None and not card.visible
