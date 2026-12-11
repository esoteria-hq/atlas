"""Auto Review re-reviews a retry asking for approval, and returns non-connector review errors to
the model instead of jumping straight to an approval card."""

import asyncio
import json
import sqlite3
from dataclasses import replace

from atlas.store import auto_review_blocks
from atlas.store.reviewed_calls import LetGo
from atlas.tools import auto_review_gate
from atlas.tools.action_decision.decision import Refused, WaitsOnCard
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import DispatchedCall, ReviewAnswer, ReviewedCall
from tests.fakes.scripted_reviewer import ScriptedReviewer, allow, block, fail
from tests.tools.test_auto_review_gate import ROUTINE, _auto_review_card, _context


def test_retry_asking_approval_re_reviews_and_lets_go_when_second_review_allows(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    calls: list[str] = []
    answers = iter([block("Need clearer user intent."), allow()])

    async def reviewer(call: ReviewedCall, _context: ToolContext) -> ReviewAnswer:
        calls.append(call.tool)
        return next(answers)

    context = _context(database, reviewer)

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
    context = _context(database, reviewer)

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
    card = _auto_review_card(waits.output, database)
    assert card.payload["tool"] == "UpdateRoutine"
    assert card.payload["review_failed"] is False


def test_failed_review_on_non_connector_tool_refuses_without_card(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    context = _context(database, ScriptedReviewer(otherwise=fail("model_busy")))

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
    from atlas.store.approvals import create_card
    from tests.tools.test_auto_review_gate import NOW

    args = {"app": "linear", "action": "create_issue", "arguments": {"title": "Fix"}}
    context = _context(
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
    review_card = _auto_review_card(waits.output, database)
    assert review_card.payload["review_failed"] is True
    assert review_card.payload["failure"] == "model_busy"


def test_failed_review_retried_with_request_approval_still_makes_card_when_review_fails_again(
    database_in_memory: sqlite3.Connection,
) -> None:
    database = database_in_memory
    reviewer = ScriptedReviewer(otherwise=fail("model_busy"))
    context = _context(database, reviewer)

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
    card = _auto_review_card(waits.output, database)
    assert card.payload["review_failed"] is True
    assert card.payload["failure"] == "model_busy"
    task = context.run_state.task
    assert task is not None
    assert auto_review_blocks.awaiting_retry(database, task.id, "UpdateRoutine", ROUTINE) is None
