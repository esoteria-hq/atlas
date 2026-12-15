"""A chat turn ends immediately when a tool call raises an approval or payment card that holds the
turn, instead of making an empty follow-up model call while the card waits."""

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.api import chat_wakes
from atlas.card_kinds import CardKind
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete, MessageSent, RunEvent
from atlas.harness.prompt import Trigger
from atlas.store import action_reviews, approvals, auto_review_blocks, sessions, tasks
from atlas.store.db import connect
from atlas.tools.registry import ToolOutcome
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.side_calls import is_side_call

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 15, 6, 0, tzinfo=UTC)
MODEL = LanguageModelConfig(
    model="gpt-6-luna",
    effort=Efforts(
        run="high",
        compression_summary="high",
        memory_upkeep="high",
        title="none",
        rolodex="low",
        vision="medium",
    ),
    compress_at_tokens=250_000,
)


def _chat_requests(fake_openai: FakeOpenAI) -> list[dict[str, object]]:
    return [body for body in fake_openai.requests if not is_side_call(body)]


def _send_outcome(arguments: str) -> ToolOutcome:
    parsed = json.loads(arguments)
    end_turn = bool(parsed.get("end_turn", True))
    return ToolOutcome(json.dumps({"sent": True}), True, "", ends_run=end_turn)


def _agent(
    connection: sqlite3.Connection,
    fake_openai: FakeOpenAI,
    tool_answers: Callable[[str, str], ToolOutcome],
) -> Agent:
    return Agent(
        connection,
        fake_openai.client(),
        language_model=MODEL,
        profile="dana",
        clock=lambda: NOW,
        tool_answers=tool_answers,
    )


def _bind_card(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    kind: CardKind,
    call_id: str,
    task: tasks.Task | None = None,
    payload: dict[str, object] | None = None,
    summary: str = "Create record in Salesforce",
) -> approvals.Card:
    owner = task or tasks.current(connection, session_id)
    assert owner is not None
    card = approvals.create_card(
        connection,
        session_id=session_id,
        tool_call_id=call_id,
        connection_id=None,
        account="Salesforce",
        kind=kind,
        payload=payload or {"tool": "RunAppAction", "arguments": {"app": "salesforce"}},
        summary=summary,
        now=NOW.timestamp(),
    )
    action_reviews.bind(connection, card.id, owner)
    return card


def _latest_call_id(connection: sqlite3.Connection, session_id: str) -> str:
    task = tasks.current(connection, session_id)
    assert task is not None
    row = connection.execute(
        "SELECT call_id FROM task_steps WHERE task_id=? ORDER BY rowid DESC LIMIT 1",
        (task.id,),
    ).fetchone()
    assert row is not None
    return str(row[0])


async def _collect(
    agent: Agent,
    session_id: str,
    text: str,
    *,
    trigger: Trigger = "chat",
    toolset: str = "chat",
    parent_id: str | None = None,
    subagent_type: str | None = None,
) -> list[RunEvent]:
    run = agent.run(
        session_id,
        text,
        trigger=trigger,
        toolset=toolset,
        parent_id=parent_id,
        subagent_type=subagent_type,
    )
    return [event async for event in run.events]


async def test_chat_turn_parks_immediately_after_send_to_user_and_held_action_card(
    fake_openai: FakeOpenAI,
) -> None:
    session_id = "chat-held-action"
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "Adding Maria Santos to Salesforce next.", "end_turn": False},
            call_id="call-send",
        )
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "salesforce", "action": "record_create"},
            call_id="call-card",
        )
    )
    fake_openai.reply("Should never be called while the approval card holds the turn.")

    with closing(connect()) as connection:

        def answer(name: str, arguments: str) -> ToolOutcome:
            if name == "SendToUser":
                return _send_outcome(arguments)
            card = _bind_card(
                connection,
                session_id,
                kind="tool.action",
                call_id=_latest_call_id(connection, session_id),
            )
            output = json.dumps(
                {"card": f"Create record is now a card (id: {card.id}).", "approval_id": card.id}
            )
            return ToolOutcome(output, True, "")

        agent = _agent(connection, fake_openai, answer)
        events = await _collect(agent, session_id, "Create Maria Santos as a Salesforce lead.")
        await agent.aclose()

        assert len(_chat_requests(fake_openai)) == 2
        sent = [e for e in events if isinstance(e, MessageSent)]
        assert [e.message.content for e in sent] == ["Adding Maria Santos to Salesforce next."]
        complete = [e for e in events if isinstance(e, MessageComplete)]
        assert len(complete) == 1
        assert complete[0].status == "complete"
        assert complete[0].text == "Adding Maria Santos to Salesforce next."
        task = tasks.current(connection, session_id)
        assert task is not None
        assert task.status == "completed"


async def test_remaining_calls_in_same_reply_are_marked_not_run_when_card_parks_turn(
    fake_openai: FakeOpenAI,
) -> None:
    session_id = "chat-remaining-calls"
    ran: list[str] = []
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "salesforce", "action": "record_create", "arguments": {"name": "first"}},
            call_id="call-1",
        ),
        ToolCall(
            "RunAppAction",
            {"app": "salesforce", "action": "record_create", "arguments": {"name": "second"}},
            call_id="call-2",
        ),
    )
    fake_openai.reply("Should never be called after the first card parked the turn.")

    with closing(connect()) as connection:

        def answer(name: str, arguments: str) -> ToolOutcome:
            call_id = _latest_call_id(connection, session_id)
            ran.append(call_id)
            card = _bind_card(connection, session_id, kind="tool.action", call_id=call_id)
            return ToolOutcome(json.dumps({"approval_id": card.id}), True, "")

        agent = _agent(connection, fake_openai, answer)
        events = await _collect(agent, session_id, "Create both leads in Salesforce.")
        await agent.aclose()

        assert ran == ["call-1"]
        assert len(_chat_requests(fake_openai)) == 1
        assert any(isinstance(e, MessageComplete) and e.status == "complete" for e in events)
        tool_messages = [
            m.message
            for m in sessions.active_history(connection, session_id)
            if m.message.role == "tool"
        ]
        by_call = {m.tool_call_id: m.content for m in tool_messages}
        assert set(by_call) == {"call-1", "call-2"}
        assert "did not run" in by_call["call-2"]


async def test_carries_on_approval_card_parks_into_waiting_approval_status(
    fake_openai: FakeOpenAI,
) -> None:
    session_id = "chat-carries-on"
    fake_openai.reply(
        ToolCall("RunAppAction", {"app": "salesforce", "action": "record_create"}, call_id="call-1")
    )
    fake_openai.reply("Should never be called while the carries-on card waits.")

    with closing(connect()) as connection:

        def answer(name: str, arguments: str) -> ToolOutcome:
            card = _bind_card(
                connection,
                session_id,
                kind="auto_review.action",
                call_id=_latest_call_id(connection, session_id),
                payload={
                    "tool": "RunAppAction",
                    "arguments": {"app": "salesforce"},
                    auto_review_blocks.RETRIED_IN_ITS_RUN_KEY: True,
                },
            )
            return ToolOutcome(json.dumps({"approval_id": card.id}), True, "")

        agent = _agent(connection, fake_openai, answer)
        events = await _collect(agent, session_id, "Run the reviewed action.")
        await agent.aclose()

        assert len(_chat_requests(fake_openai)) == 1
        assert any(isinstance(e, MessageComplete) and e.status == "complete" for e in events)
        task = tasks.current(connection, session_id)
        assert task is not None
        assert (task.status, task.wait_reason) == ("waiting", "approval")


async def test_approving_a_parked_held_action_card_wakes_chat_cleanly(
    fake_openai: FakeOpenAI,
) -> None:
    session_id = "chat-wake-after-park"
    fake_openai.reply(
        ToolCall("RunAppAction", {"app": "salesforce", "action": "record_create"}, call_id="call-1")
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "Lead created and synced to the sheet.", "end_turn": True},
            call_id="call-after-wake",
        )
    )

    with closing(connect()) as connection:
        created: list[approvals.Card] = []

        def answer(name: str, arguments: str) -> ToolOutcome:
            if name == "SendToUser":
                return _send_outcome(arguments)
            card = _bind_card(
                connection,
                session_id,
                kind="tool.action",
                call_id=_latest_call_id(connection, session_id),
            )
            created.append(card)
            return ToolOutcome(json.dumps({"approval_id": card.id}), True, "")

        agent = _agent(connection, fake_openai, answer)
        try:
            await _collect(agent, session_id, "Create the Salesforce lead.")
            assert len(_chat_requests(fake_openai)) == 1
            [card] = created

            approvals.start_sending(
                connection,
                card.id,
                card.payload,
                now=NOW.timestamp() + 1,
                by="pressed",
            )
            approvals.finish(connection, card.id, "sent")
            settled = approvals.find_card(connection, card.id)
            assert settled is not None
            chat_wakes.wake(agent, connection, [settled], now=NOW.timestamp() + 1)

            woken = tasks.current(connection, session_id)
            assert woken is not None
            assert woken.status == "ready"
            claimed = tasks.claim(connection, woken.id, agent.owner, now=NOW.timestamp() + 1)
            assert claimed is not None
            resumed = agent.run(
                session_id, claimed.instruction, trigger="chat", toolset="chat", resume_task=claimed
            )
            wake_events = [event async for event in resumed.events]
        finally:
            await agent.aclose()

        assert len(_chat_requests(fake_openai)) == 2
        sent = [e for e in wake_events if isinstance(e, MessageSent)]
        assert [e.message.content for e in sent] == ["Lead created and synced to the sheet."]


async def test_draft_card_does_not_park_the_chat_turn_early(fake_openai: FakeOpenAI) -> None:
    session_id = "chat-draft-continues"
    fake_openai.reply(
        ToolCall("DraftExternalMessage", {"channel": "email", "to": ["a@b.com"]}, call_id="call-1")
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "Drafted the email and moving on to the next task.", "end_turn": True},
            call_id="call-2",
        )
    )

    with closing(connect()) as connection:

        def answer(name: str, arguments: str) -> ToolOutcome:
            if name == "SendToUser":
                return _send_outcome(arguments)
            card = _bind_card(
                connection,
                session_id,
                kind="email.send",
                call_id=_latest_call_id(connection, session_id),
                payload={"to": ["a@b.com"], "subject": "Hi", "body": "Hello"},
                summary="Email a@b.com",
            )
            return ToolOutcome(json.dumps({"approval_id": card.id}), True, "")

        agent = _agent(connection, fake_openai, answer)
        events = await _collect(agent, session_id, "Draft an email to a@b.com.")
        await agent.aclose()

        assert len(_chat_requests(fake_openai)) == 2
        sent = [e for e in events if isinstance(e, MessageSent)]
        assert [e.message.content for e in sent] == [
            "Drafted the email and moving on to the next task."
        ]


async def test_subagent_does_not_park_early_on_a_held_action_card(fake_openai: FakeOpenAI) -> None:
    parent_session = "chat-parent"
    child_session = "child-subagent"
    fake_openai.reply(
        ToolCall("RunAppAction", {"app": "salesforce", "action": "record_create"}, call_id="call-1")
    )
    fake_openai.reply("Status: waiting on approval card for Salesforce lead.")

    with closing(connect()) as connection:
        sessions.create_session(
            connection, parent_session, source="chat", model="m", now=NOW.timestamp()
        )
        parent_msg = sessions.add_message(
            connection,
            parent_session,
            sessions.Message("user", "Handle leads"),
            now=NOW.timestamp(),
        )
        parent_task = tasks.begin(
            connection,
            session_id=parent_session,
            message_id=parent_msg,
            instruction="Handle leads",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=NOW.timestamp(),
        )

        def answer(name: str, arguments: str) -> ToolOutcome:
            card = _bind_card(
                connection,
                child_session,
                kind="tool.action",
                call_id=_latest_call_id(connection, child_session),
            )
            return ToolOutcome(json.dumps({"approval_id": card.id}), True, "")

        agent = _agent(connection, fake_openai, answer)
        events = await _collect(
            agent,
            child_session,
            "Create the Salesforce lead.",
            trigger="job",
            toolset="child",
            parent_id=parent_task.id,
            subagent_type="executor",
        )
        await agent.aclose()

        assert len(_chat_requests(fake_openai)) == 2
        complete = [e for e in events if isinstance(e, MessageComplete)]
        assert complete[-1].text == "Status: waiting on approval card for Salesforce lead."


async def test_routine_job_does_not_park_early_on_a_held_action_card(
    fake_openai: FakeOpenAI,
) -> None:
    session_id = "routine-session"
    fake_openai.reply(
        ToolCall("RunAppAction", {"app": "salesforce", "action": "record_create"}, call_id="call-1")
    )
    fake_openai.reply("Queued the Salesforce lead card for review.")

    with closing(connect()) as connection:
        sessions.create_session(
            connection, session_id, source="job", model="m", now=NOW.timestamp()
        )

        def answer(name: str, arguments: str) -> ToolOutcome:
            card = _bind_card(
                connection,
                session_id,
                kind="tool.action",
                call_id=_latest_call_id(connection, session_id),
            )
            return ToolOutcome(json.dumps({"approval_id": card.id}), True, "")

        agent = _agent(connection, fake_openai, answer)
        events = await _collect(
            agent, session_id, "Run the daily lead routine.", trigger="job", toolset="routine"
        )
        await agent.aclose()

        assert len(_chat_requests(fake_openai)) == 2
        complete = [e for e in events if isinstance(e, MessageComplete)]
        assert complete[-1].text == "Queued the Salesforce lead card for review."


async def test_preexisting_holding_card_does_not_park_an_unrelated_draft_call(
    fake_openai: FakeOpenAI,
) -> None:
    session_id = "chat-preexisting-hold"
    fake_openai.reply(
        ToolCall(
            "DraftExternalMessage", {"channel": "email", "to": ["a@b.com"]}, call_id="call-draft"
        )
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Draft ready.", "end_turn": True}, call_id="call-done")
    )

    with closing(connect()) as connection:
        sessions.create_session(
            connection, session_id, source="chat", model="m", now=NOW.timestamp()
        )

        def answer(name: str, arguments: str) -> ToolOutcome:
            if name == "SendToUser":
                return _send_outcome(arguments)
            task = tasks.current(connection, session_id)
            assert task is not None
            card = _bind_card(
                connection,
                session_id,
                kind="email.send",
                call_id=_latest_call_id(connection, session_id),
                task=task,
                payload={"to": ["a@b.com"], "subject": "Hi", "body": "Hello"},
                summary="Email a@b.com",
            )
            return ToolOutcome(json.dumps({"approval_id": card.id}), True, "")

        agent = _agent(connection, fake_openai, answer)
        run = agent.run(session_id, "Draft an email.", trigger="chat", toolset="chat")
        current_task = tasks.current(connection, session_id)
        assert current_task is not None
        _bind_card(
            connection,
            session_id,
            kind="credits.spend",
            call_id="earlier-subagent-card",
            task=current_task,
            payload={},
            summary="Spend 5 credits",
        )
        events = [event async for event in run.events]
        await agent.aclose()

        assert len(_chat_requests(fake_openai)) == 2
        sent = [e for e in events if isinstance(e, MessageSent)]
        assert [e.message.content for e in sent] == ["Draft ready."]


async def test_pending_correction_prevents_early_parking_on_held_card(
    fake_openai: FakeOpenAI,
) -> None:
    session_id = "chat-correction-during-card"
    fake_openai.reply(
        ToolCall("RunAppAction", {"app": "salesforce", "action": "record_create"}, call_id="call-1")
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "Got it, holding off per your update.", "end_turn": True},
            call_id="call-2",
        )
    )

    with closing(connect()) as connection:
        agent_ref: list[Agent] = []

        def answer(name: str, arguments: str) -> ToolOutcome:
            if name == "SendToUser":
                return _send_outcome(arguments)
            card = _bind_card(
                connection,
                session_id,
                kind="tool.action",
                call_id=_latest_call_id(connection, session_id),
            )
            task = tasks.current(connection, session_id)
            assert task is not None
            assert agent_ref[0].steer(task.id, "Actually hold off on that lead.") is not None
            return ToolOutcome(json.dumps({"approval_id": card.id}), True, "")

        agent = _agent(connection, fake_openai, answer)
        agent_ref.append(agent)
        events = await _collect(agent, session_id, "Create the Salesforce lead.")
        await agent.aclose()

        assert len(_chat_requests(fake_openai)) == 2
        sent = [e for e in events if isinstance(e, MessageSent)]
        assert [e.message.content for e in sent] == ["Got it, holding off per your update."]
