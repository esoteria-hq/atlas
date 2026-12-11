"""Auto Review re-reviews a retry asking for approval, and returns non-connector review errors to
the model instead of jumping straight to an approval card."""

import asyncio
import json
import sqlite3
import uuid
from dataclasses import replace
from datetime import UTC, datetime

from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.memory.store import MemoryStore
from atlas.store import auto_review_blocks, sessions, tasks
from atlas.store.approvals import Card, create_card, find_card
from atlas.store.reviewed_calls import LetGo
from atlas.tools import auto_review_gate
from atlas.tools.action_decision.decision import Refused, WaitsOnCard
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_context import (
    ActionContext,
    AutoReviewer,
    DecisionContext,
    DispatchedCall,
    ReviewAnswer,
    ReviewedCall,
    RunContext,
)
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow, block, fail
from tests.tools.test_auto_review_gate import NOW, ROUTINE


def _make_context(
    database: sqlite3.Connection,
    reviewer: AutoReviewer | None,
    *,
    dispatched: DispatchedCall | None = None,
) -> ToolContext:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )

    async def authorize(_name: str, _arguments: JsonObject, _context: ToolContext) -> None:
        return None

    return ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(trigger="chat", tool_call_id="call-1", task=task),
        decision=DecisionContext(
            authorize=authorize,
            authority_guard=lambda: None,
            auto_review=reviewer,
            dispatched=dispatched,
        ),
        action=ActionContext(permission_level="auto_review"),
    )


def _find_auto_review_card(output: str, database: sqlite3.Connection) -> Card:
    card = find_card(database, json.loads(output)["approval_id"])
    assert card is not None
    assert card.kind == AUTO_REVIEW_CARD
    return card


def test_retry_asking_approval_re_reviews_and_lets_go_when_second_review_allows(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    calls: list[str] = []
    answers = iter([block("Need clearer user intent."), allow()])

    async def reviewer(call: ReviewedCall, context: ToolContext) -> ReviewAnswer:
        _ = context
        calls.append(call.tool)
        return next(answers)

    context = _make_context(database, reviewer)

    first = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))
    assert isinstance(first, Refused)

    retry = replace(
        context,
        decision=replace(
            context.decision,
            dispatched=DispatchedCall("UpdateRoutine", ROUTINE, asks_approval=True),
        ),
    )
    second = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, retry))

    assert second == LetGo("auto_review")
    assert calls == ["UpdateRoutine", "UpdateRoutine"]


def test_retry_asking_approval_makes_card_when_second_review_still_blocks(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    reviewer = ScriptedReviewer(otherwise=block("Still looks unasked."))
    context = _make_context(database, reviewer)

    first = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))
    assert isinstance(first, Refused)

    retry = replace(
        context,
        decision=replace(
            context.decision,
            dispatched=DispatchedCall("UpdateRoutine", ROUTINE, asks_approval=True),
        ),
    )
    waits = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, retry))

    assert isinstance(waits, WaitsOnCard)
    assert len(reviewer.asked) == 2
    card = _find_auto_review_card(waits.output, database)
    assert card.payload["tool"] == "UpdateRoutine"
    assert card.payload["review_failed"] is False


def test_failed_review_on_non_connector_tool_refuses_without_card(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    context = _make_context(database, ScriptedReviewer(otherwise=fail("model_busy")))

    refused = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))

    assert isinstance(refused, Refused)
    said = json.loads(refused.output)
    assert said["category"] == "auto_review_error"
    assert "retry" in said["error"].lower()
    rows = database.execute("SELECT card_id FROM auto_review_blocks").fetchall()
    assert rows == [(None,)]


def test_failed_review_on_app_or_connector_tool_still_makes_card(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    args = {"app": "linear", "action": "create_issue", "arguments": {"title": "Fix"}}
    context = _make_context(
        database,
        ScriptedReviewer(otherwise=fail("model_busy")),
        dispatched=DispatchedCall("RunAppAction", args, asks_approval=False),
    )
    card = create_card(
        database,
        session_id=context.session_id,
        tool_call_id="call-app-1",
        connection_id="conn-linear",
        account="Linear",
        kind="tool.action",
        payload={"tool": "RunAppAction", "arguments": args, "context": {}},
        summary="Create Linear issue",
        now=NOW,
    )

    waits = asyncio.run(auto_review_gate.as_its_card_runs(card, context))

    assert isinstance(waits, WaitsOnCard)
    review_card = _find_auto_review_card(waits.output, database)
    assert review_card.payload["review_failed"] is True
    assert review_card.payload["failure"] == "model_busy"


def test_failed_review_retried_with_request_approval_still_makes_card_when_review_fails_again(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    reviewer = ScriptedReviewer(otherwise=fail("model_busy"))
    context = _make_context(database, reviewer)

    first = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, context))
    assert isinstance(first, Refused)

    retry = replace(
        context,
        decision=replace(
            context.decision,
            dispatched=DispatchedCall("UpdateRoutine", ROUTINE, asks_approval=True),
        ),
    )
    waits = asyncio.run(auto_review_gate.as_it_runs("UpdateRoutine", ROUTINE, retry))

    assert isinstance(waits, WaitsOnCard)
    assert len(reviewer.asked) == 2
    card = _find_auto_review_card(waits.output, database)
    assert card.payload["review_failed"] is True
    assert card.payload["failure"] == "model_busy"
    task = context.run_state.task
    assert task is not None
    assert auto_review_blocks.awaiting_retry(database, task.id, "UpdateRoutine", ROUTINE) is None
