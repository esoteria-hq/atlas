"""After a restart, a step left unfinished takes the outcome already recorded for it rather than
asking the user: the card it proposed says how it ended."""

import asyncio
import json
import sqlite3
from contextlib import closing

import pytest

from atlas.api.reconciliation import reconcile, release_stuck_read_reconciliations
from atlas.store import (
    action_reviews,
    approvals,
    financial,
    financial_recovery,
    sessions,
    step_reconciliation,
    tasks,
)
from atlas.store.db import connect
from tests.store.test_financial import NOW, finding, prepare


def _interrupted(database: sqlite3.Connection) -> tasks.Task:
    sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
    message = sessions.add_message(database, "one", sessions.Message("user", "Email Priya"), now=1)
    task = tasks.begin(
        database,
        session_id="one",
        message_id=message,
        instruction="Email Priya",
        trigger="chat",
        toolset="chat",
        owner="before",
        now=1,
    )
    tasks.start_step(database, task, "send", "email_send", "{}")
    card = approvals.create_card(
        database,
        session_id="one",
        tool_call_id="send",
        connection_id=None,
        account="dana@northwind.io",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Pricing", "body": "Hi"},
        summary="Email to priya@acme.com: Pricing",
        now=1,
    )
    action_reviews.bind(database, card.id, task)
    return task


def test_a_step_whose_card_went_out_is_completed_without_asking() -> None:
    with closing(connect()) as database:
        task = _interrupted(database)
        (card,) = approvals.cards_of_session(database, "one")
        approvals.start_sending(database, card.id, card.payload, now=2, by="pressed")
        approvals.finish(database, card.id, "sent")

        assert asyncio.run(reconcile(database, task, None, now=3)) is None
        assert not step_reconciliation.has_uncertain_steps(database, task.id)


def test_a_step_whose_card_still_waits_waits_for_the_reps_yes() -> None:
    with closing(connect()) as database:
        task = _interrupted(database)

        assert asyncio.run(reconcile(database, task, None, now=3)) == "approval"


def test_a_step_whose_card_ended_unknown_still_asks() -> None:
    with closing(connect()) as database:
        task = _interrupted(database)
        (card,) = approvals.cards_of_session(database, "one")
        approvals.start_sending(database, card.id, card.payload, now=2, by="pressed")
        approvals.finish(database, card.id, "unknown", problem="It may have gone.")

        assert asyncio.run(reconcile(database, task, None, now=3)) == "reconciliation"


def test_a_step_that_only_read_a_page_is_read_again_rather_than_asked_about() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        message = sessions.add_message(
            database, "one", sessions.Message("user", "Find Rosa"), now=1
        )
        task = tasks.begin(
            database,
            session_id="one",
            message_id=message,
            instruction="Find Rosa",
            trigger="chat",
            toolset="chat",
            owner="before",
            now=1,
        )
        tasks.start_step(database, task, "read", "ReadPageElements", "{}")

        assert asyncio.run(reconcile(database, task, None, now=3)) is None
        assert not step_reconciliation.has_uncertain_steps(database, task.id)


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("SearchPastChats", '{"query": "data room", "limit": 5}'),
        (
            "CallDynamicTool",
            '{"namespace": "linear", "toolName": "SearchLinear", "arguments": {"query": "ESO"}}',
        ),
        ("UpdateOpenItems", '{"action": "read"}'),
        ("ListIMessageConversations", '{"limit": 5}'),
        ("ReadIMessageActivity", '{"days": 3}'),
        ("SearchObsidian", '{"query": "roadmap"}'),
        ("FetchConnectedActivity", '{"connection_id": "c1"}'),
    ],
)
def test_interrupted_pure_read_steps_reconcile_without_waiting_on_the_user(
    tool_name: str, arguments: str
) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "read-one", source="job", model="gpt-6-luna", now=1)
        message = sessions.add_message(
            database, "read-one", sessions.Message("user", "Check activity"), now=1
        )
        task = tasks.begin(
            database,
            session_id="read-one",
            message_id=message,
            instruction="Check activity",
            trigger="job",
            toolset="child",
            owner="before",
            now=1,
            subagent_type="executor",
            readonly=True,
        )
        tasks.start_step(database, task, "read-call", tool_name, arguments)

        assert asyncio.run(reconcile(database, task, None, now=3)) is None
        assert not step_reconciliation.has_uncertain_steps(database, task.id)


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        (
            "CallDynamicTool",
            '{"namespace": "linear", "toolName": "CreateLinearComment", '
            '"arguments": {"issueId": "1", "body": "hi"}}',
        ),
        ("UpdateOpenItems", '{"action": "write", "id": "item-1"}'),
    ],
)
def test_interrupted_mutating_steps_still_wait_for_reconciliation(
    tool_name: str, arguments: str
) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "write-one", source="job", model="gpt-6-luna", now=1)
        message = sessions.add_message(
            database, "write-one", sessions.Message("user", "Update item"), now=1
        )
        task = tasks.begin(
            database,
            session_id="write-one",
            message_id=message,
            instruction="Update item",
            trigger="job",
            toolset="wake_up",
            owner="before",
            now=1,
        )
        tasks.start_step(database, task, "write-call", tool_name, arguments)

        assert asyncio.run(reconcile(database, task, None, now=3)) == "reconciliation"
        assert step_reconciliation.has_uncertain_steps(database, task.id)


def test_a_subagent_start_cut_off_while_waited_for_answers_with_the_subagent_it_started() -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "one", source="chat", model="gpt-6-luna", now=1)
        message = sessions.add_message(
            database, "one", sessions.Message("user", "When does Acme renew?"), now=1
        )
        parent = tasks.begin(
            database,
            session_id="one",
            message_id=message,
            instruction="When does Acme renew?",
            trigger="chat",
            toolset="chat",
            owner="before",
            now=1,
        )
        tasks.start_step(database, parent, "wait", "Task", "{}")
        sessions.create_session(database, "child", source="job", model="gpt-6-luna", now=1)
        job = sessions.add_message(
            database, "child", sessions.Message("user", "Find Acme's renewal date."), now=1
        )
        child = tasks.begin(
            database,
            session_id="child",
            message_id=job,
            instruction="Find Acme's renewal date.",
            trigger="job",
            toolset="child",
            owner="before",
            now=1,
            parent_id=parent.id,
            delegation_key=parent.id + ":wait",
            subagent_type="executor",
        )

        assert step_reconciliation.has_uncertain_steps(database, parent.id)
        assert asyncio.run(reconcile(database, parent, None, now=3)) is None
        assert not step_reconciliation.has_uncertain_steps(database, parent.id)
        [answer] = [
            m for m in sessions.active_messages(database, "one") if m.tool_call_id == "wait"
        ]
        told = json.loads(answer.content)
        assert (told["subagent_id"], told["status"]) == (child.id, "running")
        assert "arrives as a message" in told["note"]


def _findings_cut_off(database: sqlite3.Connection) -> tuple[str, tasks.Task]:
    key = prepare(database)
    session = "research"
    assert financial.start(database, key, 1, session, NOW)
    sessions.create_session(database, session, source="job", model="test", now=NOW)
    message = sessions.add_message(
        database, session, sessions.Message("user", "Assess the prepared card."), now=NOW
    )
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Assess the prepared card.",
        trigger="job",
        toolset="financial",
        owner="before",
        now=NOW,
    )
    tasks.start_step(database, task, "submit", "SubmitFinancialFindings", "{}")
    return key, task


def _told(database: sqlite3.Connection, task: tasks.Task) -> sessions.Message:
    [answer] = [
        m for m in sessions.active_messages(database, task.session_id) if m.tool_call_id == "submit"
    ]
    return answer


def test_findings_saved_before_a_restart_are_told_as_recorded() -> None:
    with closing(connect()) as database:
        _, task = _findings_cut_off(database)
        financial.submit(database, task.session_id, finding(), NOW)

        assert asyncio.run(reconcile(database, task, None, now=NOW + 1)) is None

        assert not step_reconciliation.has_uncertain_steps(database, task.id)
        answer = _told(database, task)
        assert json.loads(answer.content) == {"assessed": True}
        assert answer.display_metadata is not None and answer.display_metadata.ok


def test_findings_a_restart_cut_off_before_they_were_saved_are_submitted_again() -> None:
    with closing(connect()) as database:
        _, task = _findings_cut_off(database)

        assert asyncio.run(reconcile(database, task, None, now=NOW + 1)) is None

        told = json.loads(_told(database, task).content)["error"]
        assert "nothing was recorded" in told and "submit them again" in told


def test_findings_cut_off_by_a_restart_are_recorded_once() -> None:
    with closing(connect()) as database:
        key, task = _findings_cut_off(database)
        financial.submit(database, task.session_id, finding(), NOW)
        assert asyncio.run(reconcile(database, task, None, now=NOW + 1)) is None

        with pytest.raises(ValueError, match="stale"):
            financial.submit(database, task.session_id, finding(), NOW + 2)
        recovered = financial_recovery.maintain(database, set(), NOW + 3)

        assert database.execute(
            "SELECT COUNT(*) FROM financial_assessments WHERE card_key=?", (key,)
        ).fetchone() == (1,)
        assert recovered.stop_tasks == (task.id,)


def test_release_stuck_read_reconciliations_unsticks_pure_read_and_leaves_mutating_waiting() -> (
    None
):
    with closing(connect()) as database:
        sessions.create_session(database, "stuck-read", source="job", model="gpt-6-luna", now=1)
        m1 = sessions.add_message(
            database, "stuck-read", sessions.Message("user", "Check chats"), now=1
        )
        read_task = tasks.begin(
            database,
            session_id="stuck-read",
            message_id=m1,
            instruction="Check chats",
            trigger="job",
            toolset="child",
            owner="before",
            now=1,
            readonly=True,
        )
        tasks.start_step(database, read_task, "c-read", "SearchPastChats", '{"query": "x"}')
        tasks.finish(database, read_task, "waiting", now=2, wait_reason="reconciliation")

        write_task = _interrupted(database)
        tasks.finish(database, write_task, "waiting", now=2, wait_reason="reconciliation")

        assert release_stuck_read_reconciliations(database, now=3) == 1
        released = tasks.find(database, read_task.id)
        still_waiting = tasks.find(database, write_task.id)
        assert released is not None and released.status == "ready" and released.wait_reason is None
        assert not step_reconciliation.has_uncertain_steps(database, read_task.id)
        assert (
            still_waiting is not None
            and still_waiting.status == "waiting"
            and still_waiting.wait_reason == "reconciliation"
        )
