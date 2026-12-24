"""Financial recovery lets owned submitted runs finish while stopping orphaned jobs."""

import sqlite3
import uuid
from contextlib import closing

from atlas.store import financial, financial_corrections, financial_recovery, sessions, tasks
from atlas.store.db import connect
from tests.store.test_financial import NOW, finding, prepare


def _start_research(database: sqlite3.Connection) -> tuple[str, str, tasks.Task]:
    key = prepare(database)
    session = uuid.uuid4().hex
    assert financial.start(database, key, 1, session, NOW)
    sessions.create_session(database, session, source="job", model="test", now=NOW)
    message = sessions.add_message(
        database, session, sessions.Message("user", "Assess the prepared card."), now=NOW
    )
    job = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Assess the prepared card.",
        trigger="job",
        toolset="financial",
        owner="runner",
        now=NOW,
    )
    return key, session, job


def test_submitted_owned_run_is_not_stopped_across_maintenance_ticks() -> None:
    with closing(connect()) as database:
        _, session, job = _start_research(database)
        owned = {session}
        financial.submit(database, session, finding(), NOW)

        first = financial_recovery.maintain(database, owned, NOW + 0.25)
        assert first.stop_tasks == ()
        assert session in first.sessions
        owned.intersection_update(first.sessions)
        assert owned == {session}
        running = tasks.find(database, job.id)
        assert running is not None and running.status == "running" and not running.stop_requested

        second = financial_recovery.maintain(database, owned, NOW + 0.5)
        assert second.stop_tasks == ()
        assert session in second.sessions
        owned.intersection_update(second.sessions)
        assert owned == {session}
        still_running = tasks.find(database, job.id)
        assert (
            still_running is not None
            and still_running.status == "running"
            and not still_running.stop_requested
        )

        tasks.finish(database, still_running, "completed", now=NOW + 0.6)

        third = financial_recovery.maintain(database, owned, NOW + 0.75)
        assert third.stop_tasks == ()
        assert session not in third.sessions
        owned.intersection_update(third.sessions)
        assert owned == set()
        completed = tasks.find(database, job.id)
        assert (
            completed is not None
            and completed.status == "completed"
            and not completed.stop_requested
        )


def test_submitted_unowned_run_after_restart_is_still_stopped() -> None:
    with closing(connect()) as database:
        _, session, job = _start_research(database)
        financial.submit(database, session, finding(), NOW)

        recovered = financial_recovery.maintain(database, set(), NOW + 1)

        assert recovered.stop_tasks == (job.id,)
        assert recovered.sessions == frozenset()
        stopped = tasks.find(database, job.id)
        assert stopped is not None and stopped.status == "stopped" and stopped.stop_requested


def test_superseded_owned_run_without_submission_is_still_stopped() -> None:
    with closing(connect()) as database:
        key, session, job = _start_research(database)
        owned = {session}
        database.execute(
            "UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL "
            "WHERE card_key=?",
            (key,),
        )

        recovered = financial_recovery.maintain(database, owned, NOW + 1)

        assert recovered.stop_tasks == (job.id,)
        assert session not in recovered.sessions
        stopped = tasks.find(database, job.id)
        assert stopped is not None and stopped.status == "stopped" and stopped.stop_requested


def test_submitted_owned_run_still_finishes_if_card_is_requeued_before_turn_ends() -> None:
    with closing(connect()) as database:
        key, session, job = _start_research(database)
        owned = {session}
        financial.submit(database, session, finding(), NOW)
        database.execute(
            "UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL "
            "WHERE card_key=?",
            (key,),
        )

        recovered = financial_recovery.maintain(database, owned, NOW + 0.25)

        assert recovered.stop_tasks == ()
        assert session in recovered.sessions
        running = tasks.find(database, job.id)
        assert running is not None and running.status == "running" and not running.stop_requested


def test_submitted_owned_run_that_parks_waiting_is_stopped() -> None:
    with closing(connect()) as database:
        _, session, job = _start_research(database)
        owned = {session}
        financial.submit(database, session, finding(), NOW)
        tasks.finish(database, job, "waiting", now=NOW + 0.1, wait_reason="stalled")

        recovered = financial_recovery.maintain(database, owned, NOW + 1)

        assert recovered.stop_tasks == (job.id,)
        assert session not in recovered.sessions
        stopped = tasks.find(database, job.id)
        assert stopped is not None and stopped.status == "stopped"


def test_user_corrected_card_stops_unsubmitted_owned_research() -> None:
    with closing(connect()) as database:
        key, first_session, first_job = _start_research(database)
        financial.submit(database, first_session, finding(), NOW)
        tasks.finish(database, first_job, "completed", now=NOW + 0.1)
        database.execute(
            "UPDATE financial_cards SET revision=revision+1,state='pending',session_id=NULL "
            "WHERE card_key=?",
            (key,),
        )
        session = uuid.uuid4().hex
        assert financial.start(database, key, 2, session, NOW + 0.5)
        sessions.create_session(database, session, source="job", model="test", now=NOW + 0.5)
        message = sessions.add_message(
            database,
            session,
            sessions.Message("user", "Reassess the prepared card."),
            now=NOW + 0.5,
        )
        job = tasks.begin(
            database,
            session_id=session,
            message_id=message,
            instruction="Reassess the prepared card.",
            trigger="job",
            toolset="financial",
            owner="runner",
            now=NOW + 0.5,
        )
        owned = {session}
        assert financial_corrections.say(database, key, 50000, "USD", "grow", NOW + 0.6)

        recovered = financial_recovery.maintain(database, owned, NOW + 1)

        assert recovered.stop_tasks == (job.id,)
        assert session not in recovered.sessions
        stopped = tasks.find(database, job.id)
        assert stopped is not None and stopped.status == "stopped"
