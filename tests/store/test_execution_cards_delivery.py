"""Card delivery (`execution_cards.deliver_due`): a card held for later shows once its hold ends,
and a card delivery declined, or one that never had a hold, costs every later pass nothing; work
that ends with no run to finish it (a coding job stopped on its card) shows its card itself."""

import sqlite3
import uuid
from contextlib import closing

import pytest

from atlas.coding_job_results import Result
from atlas.store import (
    card_dismissals,
    coding_jobs,
    coordinator_reports,
    execution_attention,
    execution_cards,
    observations,
    routine_automation,
    routines,
    sessions,
    tasks,
)
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked, run_of, scheduled_from, woken

LATER = NOW + 60


def _statements(database: sqlite3.Connection, now: float) -> int:
    """The statements one delivery pass runs."""
    ran: list[str] = []
    database.set_trace_callback(ran.append)
    try:
        execution_cards.deliver_due(database, now)
    finally:
        database.set_trace_callback(None)
    return len(ran)


def _mail(message: str, *, mine: bool, at: float) -> observations.Observation:
    return observations.Observation(
        "mail.changed",
        "acme-mail",
        message,
        message,
        at,
        {"message": {"thread_id": "kush-thread"}, "from_user": mine},
    )


def _work(database: sqlite3.Connection, title: str) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="job", model="gpt", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", title), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=title,
        trigger="job",
        toolset="routine",
        owner="atlas",
        now=NOW,
    )


def _completed(database: sqlite3.Connection, task_id: str, *, deliver_at: float | None) -> None:
    database.execute("UPDATE tasks SET status='completed',result='' WHERE id=?", (task_id,))
    database.execute(
        "UPDATE execution_cards SET deliver_at=? WHERE task_id=?", (deliver_at, task_id)
    )


def _answered(database: sqlite3.Connection, *, deliver_at: float | None) -> str:
    """A finished Wake-up's card with words, on a thread the user answered after it was made."""
    receipt = observations.receive(database, _mail("m1", mine=False, at=NOW), NOW).id
    task = _work(database, "Reply to Kush")
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id,"
        "communication) VALUES(?,NULL,'Reply to Kush',?,'event',?,'A reply.')",
        (task.id, NOW, receipt),
    )
    _completed(database, task.id, deliver_at=deliver_at)
    observations.receive(database, _mail("m2", mine=True, at=NOW + 10), NOW + 10)
    return task.id


def _empty(database: sqlite3.Connection, origin: str, *, deliver_at: float | None) -> str:
    """A finished run's card with nothing to show: no words, no result, nothing it made."""
    routine = scheduled_from(database, asked(database, "Follow Acme's contract"))
    task = run_of(database, routine, check=origin == "check")
    _completed(database, task.id, deliver_at=deliver_at)
    return task.id


def _shown_by_the_coordinator(database: sqlite3.Connection) -> tuple[routines.Routine, str]:
    """A routine run's card with words, held to `LATER`, that the Coordinator chose to show."""
    routine = scheduled_from(database, asked(database, "Follow Acme's contract"))
    task = run_of(database, routine)
    execution_cards.communicate(
        database,
        task.id,
        title="Acme signed",
        text="Acme's signed contract came in.",
        category="grow",
        reason="The deal closes.",
        quiet=False,
    )
    _completed(database, task.id, deliver_at=LATER)
    coordinator_reports.report(database, task.id, "done", NOW)
    coordinator_reports.decide(database, task.id, "show", "", NOW)
    return routine, task.id


def _visible(database: sqlite3.Connection, task_id: str) -> bool:
    return task_id in {card.task_id for card in execution_cards.list_cards(database)}


def test_a_withdrawn_card_is_handled_once_and_never_again() -> None:
    with closing(connect()) as database:
        nothing = _statements(database, NOW + 100)
        card = _answered(database, deliver_at=LATER)

        execution_cards.deliver_due(database, NOW + 100)
        withdrawn = card_dismissals.find(database, card)
        assert withdrawn is not None
        assert withdrawn.withdrawn_reason == execution_cards.MOVED_ON
        assert withdrawn.dismissed_at == NOW + 100

        assert [_statements(database, NOW + 100 + n) for n in (1, 2, 3)] == [nothing] * 3
        still = card_dismissals.find(database, card)
        assert still is not None and still.dismissed_at == NOW + 100


@pytest.mark.parametrize("origin", ["check", "routine"])
def test_a_card_with_nothing_to_show_is_handled_once_and_never_again(origin: str) -> None:
    with closing(connect()) as database:
        nothing = _statements(database, NOW + 100)
        card = _empty(database, origin, deliver_at=LATER)

        execution_cards.deliver_due(database, NOW + 100)
        assert not _visible(database, card)
        assert not execution_attention.find(database, card).dismissed

        assert [_statements(database, NOW + 100 + n) for n in (1, 2, 3)] == [nothing] * 3


@pytest.mark.parametrize("kind", ["withdrawn", "nothing to show"])
def test_a_card_never_held_is_not_delivery_s_business(kind: str) -> None:
    with closing(connect()) as database:
        nothing = _statements(database, NOW + 100)
        if kind == "withdrawn":
            _answered(database, deliver_at=None)
        else:
            _empty(database, "check", deliver_at=None)

        assert _statements(database, NOW + 100) == nothing


def test_a_held_card_shows_when_its_time_comes() -> None:
    with closing(connect()) as database:
        task = _work(database, "Pipeline check")
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,communication) VALUES(?,NULL,'Pipeline check',?,'event','',"
            "'Two deals went quiet.')",
            (task.id, NOW),
        )
        _completed(database, task.id, deliver_at=LATER)

        execution_cards.deliver_due(database, NOW + 30)
        assert not _visible(database, task.id)
        execution_cards.deliver_due(database, NOW + 100)
        assert _visible(database, task.id)


def test_a_paused_routines_held_card_shows_at_once() -> None:
    with closing(connect()) as database:
        routine, card = _shown_by_the_coordinator(database)
        execution_cards.deliver_due(database, NOW + 1)
        assert not _visible(database, card)

        routine_automation.pause_tree(database, routine.id, NOW + 2)
        execution_cards.deliver_due(database, NOW + 3)

        assert _visible(database, card)


def test_a_stopped_routines_held_card_shows_at_once() -> None:
    with closing(connect()) as database:
        routine, card = _shown_by_the_coordinator(database)
        execution_cards.deliver_due(database, NOW + 1)
        assert not _visible(database, card)

        routine_automation.stop_routine(database, routine.id, NOW + 2)
        execution_cards.deliver_due(database, NOW + 3)

        assert _visible(database, card)


def test_a_deleted_routines_held_card_shows_at_once() -> None:
    with closing(connect()) as database:
        routine, card = _shown_by_the_coordinator(database)
        execution_cards.deliver_due(database, NOW + 1)
        assert not _visible(database, card)

        # Delete cancels the routine's work this way and leaves the routine's state as it was.
        routine_automation.stop_occurrences(database, routine.id, NOW + 2)
        execution_cards.deliver_due(database, NOW + 3)

        assert _visible(database, card)


def test_a_wake_ups_card_shows_once_the_user_stops_its_coding_job_on_the_jobs_card() -> None:
    with closing(connect()) as database:
        task = woken(database)
        execution_cards.communicate(
            database,
            task.id,
            title="Checkout fix started",
            text="A coding job is fixing the checkout bug.",
            category="save",
            reason="Checkout errors lose orders.",
            quiet=False,
        )
        job = coding_jobs.Job(
            "job-1",
            task.id,
            "atlas",
            "cloud_computer",
            "acme/site",
            "Fix checkout",
            None,
            NOW,
            None,
        )
        coding_jobs.started(database, job, give_up_at=NOW + 3600)
        tasks.finish(database, task, "waiting", now=NOW + 1, wait_reason=coding_jobs.WAIT)
        assert not _visible(database, task.id)

        coding_jobs.stopped_on_its_card(database, "job-1", now=NOW + 2)
        coding_jobs.observed(database, "job-1", Result(state="stopped"), now=NOW + 3)
        execution_cards.deliver_due(database, NOW + 4)

        done = tasks.find(database, task.id)
        assert done is not None and done.status == "completed"
        assert _visible(database, task.id)
