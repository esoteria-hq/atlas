"""The scope check a call passes under its task (`within_scope`): it stops the call once the
user's directions change."""

import asyncio
import sqlite3
import uuid
from datetime import UTC, datetime

import pytest

from atlas.authority import AuthorityChanged
from atlas.memory.store import MemoryStore
from atlas.store import sessions, task_directions, tasks
from atlas.tools.registry import JsonObject, ToolContext, registered_names, within_scope
from atlas.tools.tool_context import DecisionContext, RunContext

NOW = 1791532800.0


@pytest.fixture
def database(database_in_memory: sqlite3.Connection) -> sqlite3.Connection:
    return database_in_memory


def _context(database: sqlite3.Connection, answer: str | bool | None) -> ToolContext:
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

    async def authorize(
        _name: str, _arguments: JsonObject, _context: ToolContext
    ) -> str | bool | None:
        return answer

    return ToolContext(
        session_id=session,
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
        run_state=RunContext(trigger="chat", tool_call_id="call-1", task=task),
        decision=DecisionContext(authorize=authorize),
    )


@pytest.mark.parametrize("answer", [None, False, True])
def test_a_call_in_scope_goes_with_a_guard_and_never_waits_on_a_card_for_it(
    database: sqlite3.Connection, answer: bool | None
) -> None:
    context = _context(database, answer)

    checked = asyncio.run(within_scope("UpdateCrmRecord", {"name": "Acme"}, context))

    assert isinstance(checked, ToolContext)
    assert checked.action.review_required is False
    assert checked.decision.authority_guard is not None
    checked.decision.authority_guard()
    assert context.run_state.task is not None
    task_directions.add_authority(
        database, context.run_state.task.id, "Only Acme's record", now=NOW
    )
    with pytest.raises(AuthorityChanged):
        checked.decision.authority_guard()


def test_the_gates_refusal_is_the_calls(database: sqlite3.Connection) -> None:
    context = _context(database, "This task no longer owns its execution.")

    checked = asyncio.run(within_scope("UpdateCrmRecord", {"name": "Acme"}, context))

    assert checked == "This task no longer owns its execution."


def test_with_no_gate_the_call_cant_be_checked(database: sqlite3.Connection) -> None:
    from dataclasses import replace

    base = _context(database, None)
    context = replace(base, decision=replace(base.decision, authorize=None))

    checked = asyncio.run(within_scope("UpdateCrmRecord", {"name": "Acme"}, context))

    assert checked == "Requested scope cannot be checked outside the executor."


def test_the_check_for_a_card_atlas_made_is_no_tool_dispatch_could_ask_about() -> None:
    assert "stacked_sales_action" not in registered_names()
