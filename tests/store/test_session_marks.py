"""The rail's mark for a session whose job waits on a helper job: the helper's wait on the user
is the session's."""

import sqlite3
from contextlib import closing

from atlas.store import chat_turns, sessions, tasks
from atlas.store.db import connect


def _job(database: sqlite3.Connection, parent: tasks.Task | None = None) -> tasks.Task:
    return tasks.begin(
        database,
        session_id="one",
        message_id=1,
        instruction="Build the list" if parent is None else "Read LinkedIn profiles",
        trigger="chat",
        toolset="child" if parent else "chat",
        owner="runner",
        now=1,
        parent_id=parent.id if parent else None,
    )


def test_a_job_waiting_on_a_helper_that_waits_on_the_rep_needs_the_rep() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(database, "one", sessions.Message("user", "Build the list"), now=1)
        job = _job(database)
        helper = _job(database, job)
        tasks.finish(database, job, "waiting", now=2, wait_reason="children")
        assert chat_turns.marks(database, now=5) == {"one": "working"}

        tasks.finish(database, helper, "waiting", now=3, wait_reason="sign-in")
        assert chat_turns.marks(database, now=5) == {"one": "needs_you"}


def test_a_chat_whose_only_waiting_card_is_set_aside_needs_nothing_until_it_comes_back() -> None:
    from atlas.store import approval_attention, approvals

    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(database, "one", sessions.Message("user", "Email Priya"), now=1)
        job = _job(database)
        card = approvals.create_card(
            database,
            session_id="one",
            tool_call_id="call-1",
            connection_id=None,
            account="rep@acme.com",
            kind="email.send",
            payload={"to": ["priya@acme.com"], "subject": "Hi", "body": "Hi"},
            summary="Email to priya@acme.com: Hi",
            now=2,
        )
        tasks.finish(database, job, "waiting", now=2, wait_reason="approval")
        assert chat_turns.marks(database, now=5) == {"one": "needs_you"}

        approval_attention.set_aside(database, card.id, until=10_000)
        assert chat_turns.marks(database, now=5) == {}
        assert chat_turns.marks(database, now=10_000) == {"one": "needs_you"}

        approval_attention.back_now(database, card.id, 5)
        assert chat_turns.marks(database, now=5) == {"one": "needs_you"}


def test_a_chat_whose_question_is_set_aside_needs_nothing_until_its_morning() -> None:
    from atlas.store import execution_attention

    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(database, "one", sessions.Message("user", "Draft it"), now=1)
        job = _job(database)
        tasks.finish(database, job, "waiting", now=2, wait_reason="answer")
        assert chat_turns.marks(database, now=5) == {"one": "needs_you"}

        execution_attention.question_not_now(database, job.id, until=10_000)
        assert chat_turns.marks(database, now=5) == {}
        assert chat_turns.marks(database, now=10_001) == {"one": "needs_you"}


def test_a_chat_turn_that_answered_with_a_card_waiting_still_needs_the_user() -> None:
    from atlas.store import action_reviews, approval_attention, approvals

    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(database, "one", sessions.Message("user", "Email Priya"), now=1)
        job = _job(database)
        card = approvals.create_card(
            database,
            session_id="one",
            tool_call_id="call-1",
            connection_id=None,
            account="rep@acme.com",
            kind="email.send",
            payload={"to": ["priya@acme.com"], "subject": "Hi", "body": "Hi"},
            summary="Email to priya@acme.com: Hi",
            now=2,
        )
        action_reviews.bind(database, card.id, job)
        tasks.finish(database, job, "completed", now=2)
        assert chat_turns.marks(database, now=5) == {"one": "needs_you"}

        approval_attention.set_aside(database, card.id, until=10_000)
        assert chat_turns.marks(database, now=5) == {}

        approval_attention.back_now(database, card.id, 5)
        approvals.dismiss(database, card.id, now=6, by="pressed")
        assert chat_turns.marks(database, now=7) == {}


def _email_card(database: sqlite3.Connection, call: str) -> str:
    from atlas.store import approvals

    return approvals.create_card(
        database,
        session_id="one",
        tool_call_id=call,
        connection_id=None,
        account="user@acme.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Hi", "body": "Hi"},
        summary="Email to priya@acme.com: Hi",
        now=2,
    ).id


def test_a_chat_with_one_card_set_aside_and_another_waiting_still_needs_the_user() -> None:
    from atlas.store import approval_attention

    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(database, "one", sessions.Message("user", "Email Priya"), now=1)
        job = _job(database)
        aside = _email_card(database, "call-1")
        _email_card(database, "call-2")
        tasks.finish(database, job, "waiting", now=2, wait_reason="approval")

        approval_attention.set_aside(database, aside, until=10_000)

        assert chat_turns.marks(database, now=5) == {"one": "needs_you"}


def test_a_chat_turn_that_answered_with_its_card_going_out_is_working() -> None:
    from atlas.store import action_reviews, approvals

    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        sessions.add_message(database, "one", sessions.Message("user", "Email Priya"), now=1)
        job = _job(database)
        card = _email_card(database, "call-1")
        action_reviews.bind(database, card, job)
        tasks.finish(database, job, "completed", now=2)
        found = approvals.find_card(database, card)
        assert found is not None

        assert approvals.start_sending(database, card, found.payload, now=3, by="pressed")
        assert chat_turns.marks(database, now=5) == {"one": "working"}
