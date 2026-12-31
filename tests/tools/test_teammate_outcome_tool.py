"""Tests for the `TeammateOutcome` tool schema, toolset scoping, actions, and bundled skill."""

from __future__ import annotations

import json
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

from atlas.api import teammate_outcomes as api_outcomes
from atlas.memory.store import MemoryStore
from atlas.skills import catalog as skill_catalog
from atlas.store import db, routines, sessions, tasks, teammate_outcomes, teammates
from atlas.tools.offered_toolsets import DIRECT_CHAT_EXCLUDED
from atlas.tools.registry import ToolContext, assemble_tools, declaration, subagent_manifest
from atlas.tools.teammates import TEAMMATE_OUTCOME, TEAMMATE_TOOLS
from atlas.tools.tool_context import RunContext
from atlas.tools.toolsets import TOOLSETS
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def _dynamic(arguments: dict[str, Any], *, call_id: str) -> ToolCall:
    return ToolCall(
        "CallDynamicTool",
        {"namespace": "atlas", "toolName": TEAMMATE_OUTCOME, "arguments": arguments},
        call_id=call_id,
    )


def _tool_output(fake_openai: FakeOpenAI, call_id: str) -> dict[str, Any]:
    for request in fake_openai.requests:
        for item in request["input"]:
            if item.get("type") == "function_call_output" and item.get("call_id") == call_id:
                return json.loads(item["output"])
    raise AssertionError(f"No tool output recorded for call_id={call_id!r}")


def test_teammate_outcome_tool_schema_budget_and_toolset_scoping() -> None:
    assert TEAMMATE_OUTCOME in TEAMMATE_TOOLS
    assert TEAMMATE_OUTCOME in DIRECT_CHAT_EXCLUDED
    assert TEAMMATE_OUTCOME in TOOLSETS["chat"]
    assert TEAMMATE_OUTCOME in TOOLSETS["routine"]
    assert TEAMMATE_OUTCOME not in TOOLSETS["direct_chat"]
    assert TEAMMATE_OUTCOME not in TOOLSETS["compose"]
    assert TEAMMATE_OUTCOME not in TOOLSETS["proactive"]

    for subagent_type in ("executor", "knowledgeWork", "computerUse", "userComputerUse"):
        assert TEAMMATE_OUTCOME not in subagent_manifest(subagent_type).gives, subagent_type

    decl = declaration(TEAMMATE_OUTCOME)
    assert decl is not None
    serialized = json.dumps(decl.schema)
    assert len(serialized) < 4_000, f"TeammateOutcome schema too large: {len(serialized)} chars"

    _, chat_catalog = assemble_tools("chat")
    assert TEAMMATE_OUTCOME in {t["name"] for t in chat_catalog}


def test_teammate_outcome_bundled_skill_is_discoverable() -> None:
    skills = {s.name: s for s in skill_catalog.catalog() if s.origin == "bundled"}
    assert "teammate-outcomes" in skills
    body = skill_catalog.read_member(skills["teammate-outcomes"].directory, "SKILL.md").decode()
    assert "TeammateOutcome" in body
    assert "AtlasCode" in body
    assert "USD" in body


def _verify_direct_and_routine_calls(
    primary: dict[str, Any], outcome_id: str, reading_id: str
) -> None:
    with closing(db.connect()) as database:
        teammate_outcomes.decide_plan(
            database,
            outcome_id,
            teammate_outcomes.PlanDecisionOptions(revision=2, decision="approve"),
            now=NOW.timestamp() + 10,
        )
        ctx = ToolContext(
            session_id=primary["session_id"],
            memory=MemoryStore(),
            database=database,
            clock=lambda: NOW,
        )
        edited = json.loads(
            api_outcomes.invoke(
                {"action": "edit_reading", "reading_id": reading_id, "value": 3.3},
                ctx,
            )
        )
        assert edited["outcome"]["latest_value"] == 3.3

        complete_prop = json.loads(
            api_outcomes.invoke({"action": "propose_complete", "note": "Hit 4.6%"}, ctx)
        )
        assert complete_prop["card_kind"] == "complete"

        stop_prop = json.loads(
            api_outcomes.invoke({"action": "stop", "note": "Switching focus"}, ctx)
        )
        assert stop_prop["immediate"] is False
        assert stop_prop["card_kind"] == "stop"

        other_sid = "direct-session-1"
        sessions.create_session(
            database, other_sid, source="chat", model="gpt-5", now=NOW.timestamp()
        )
        non_tm_ctx = ToolContext(
            session_id=other_sid, memory=MemoryStore(), database=database, clock=lambda: NOW
        )
        assert "error" in json.loads(api_outcomes.invoke({"action": "get"}, non_tm_ctx))

        member = teammates.get_teammate(database, primary["id"])
        assert member is not None
        routine = routines.save(
            database,
            routine_id=None,
            name="Outcome check",
            instruction="Measure conversion.",
            schedule="0 9 * * *",
            timezone="UTC",
            enabled=True,
            next_at=NOW.timestamp() + 86400,
            now=NOW.timestamp(),
        )
        routines.bind_teammate(database, routine.id, member.id, member.session_id)
        r_sid = "routine-caller-sid"
        sessions.create_session(database, r_sid, source="job", model="gpt-5", now=NOW.timestamp())
        r_msg = sessions.add_message(
            database,
            r_sid,
            sessions.Message(role="user", content="Run outcome check"),
            now=NOW.timestamp(),
        )
        r_task = tasks.begin(
            database,
            session_id=r_sid,
            message_id=r_msg,
            instruction="Run outcome check",
            trigger="routine",
            toolset="routine",
            owner="test",
            now=NOW.timestamp(),
        )
        database.execute(
            "INSERT INTO routine_runs (routine_id, task_id, scheduled_at, occurrence) "
            "VALUES (?, ?, ?, ?)",
            (routine.id, r_task.id, NOW.timestamp(), "occ-1"),
        )
        database.commit()
        routine_ctx = ToolContext(
            session_id=r_sid,
            memory=MemoryStore(),
            database=database,
            clock=lambda: NOW,
            run_state=RunContext(task=r_task),
        )
        got_from_routine = json.loads(api_outcomes.invoke({"action": "get"}, routine_ctx))
        assert got_from_routine["outcome"]["id"] == outcome_id


def test_teammate_outcome_tool_all_actions_and_guards(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    [primary] = rpc.call("teammate.list")["teammates"]

    fake_openai.reply(
        _dynamic({"action": "get"}, call_id="c-get-empty"),
        _dynamic(
            {
                "action": "track_metric",
                "metric_name": "Checkout conversion",
                "title": "Lift checkout conversion",
                "goal": "Raise checkout conversion from 3.2% to 4.5%",
                "unit": "%",
                "cadence": "daily",
                "direction": "up",
            },
            call_id="c-track",
        ),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Proposed tracking Checkout conversion.", "end_turn": True},
            call_id="c-say-1",
        )
    )
    rpc.call("session.resume", {"session_id": primary["session_id"]})
    rpc.submit(primary["session_id"], "Help me lift checkout conversion to 4.5%.")

    assert _tool_output(fake_openai, "c-get-empty")["outcome"] is None
    track_out = _tool_output(fake_openai, "c-track")
    assert track_out["card_kind"] == "metric"
    outcome_id = track_out["outcome"]["id"]

    with closing(db.connect()) as database:
        teammate_outcomes.answer_metric(database, outcome_id, "track", now=NOW.timestamp())

    fake_openai.reply(
        _dynamic(
            {
                "action": "record_readings",
                "readings": [
                    {"observed_at": "2026-12-28T00:00:00Z", "value": 3.1, "note": "Mon"},
                    {"observed_at": "2026-12-30T00:00:00Z", "value": 3.2, "note": "Wed"},
                ],
            },
            call_id="c-readings",
        ),
        _dynamic(
            {
                "action": "set_tasks",
                "tasks": [
                    {
                        "title": "Simplify address form",
                        "expected_effect": "+0.8%",
                        "estimated_usd": 4.0,
                        "status": "todo",
                    }
                ],
            },
            call_id="c-tasks",
        ),
        _dynamic({"action": "set_info", "info": "Stripe checkout funnel"}, call_id="c-info"),
        _dynamic(
            {
                "action": "propose_plan",
                "target": 4.5,
                "budget_period": "lifetime",
                "budget_usd": 20.0,
                "note": "Start with highest-ROI checkout UX fix.",
            },
            call_id="c-plan",
        ),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Proposed plan.", "end_turn": True},
            call_id="c-say-2",
        )
    )
    rpc.submit(primary["session_id"], "Great, backfill readings and propose a plan.")

    readings_out = _tool_output(fake_openai, "c-readings")
    assert (readings_out["recorded_count"], readings_out["outcome"]["baseline"]) == (2, 3.1)
    assert _tool_output(fake_openai, "c-tasks")["outcome"]["tasks"][0]["title"] == (
        "Simplify address form"
    )
    assert _tool_output(fake_openai, "c-info")["outcome"]["info"] == "Stripe checkout funnel"
    plan_out = _tool_output(fake_openai, "c-plan")
    assert (plan_out["card_kind"], plan_out["revision"]) == ("plan", 2)

    _verify_direct_and_routine_calls(
        primary, outcome_id, readings_out["outcome"]["readings"][1]["id"]
    )
