import asyncio
import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas import config
from atlas.config import ExecutionPolicy
from atlas.harness import delegation
from atlas.harness.agent import Agent
from atlas.harness.events import MessageComplete
from atlas.harness.helper_clocks import (
    CacheKeepaliveTracker,
    ProgressPingClock,
    WrapUpClock,
    format_progress_ping,
)
from atlas.harness.loop_guards import MESSAGE_FLOOD_STOPPED, LoopGuard
from atlas.memory.store import MemoryStore
from atlas.store import db, sessions, tasks
from atlas.tools.registry import ToolContext, definitions
from atlas.tools.tool_context import CatalogContext, RunContext
from atlas.tools.toolsets import tools_in
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def test_wrap_up_clock_triggers_at_85_percent_step_budget_and_repeats_every_5_min() -> None:
    clock = WrapUpClock(started_at=1_000.0, wall_budget_s=None, step_budget=20)

    assert clock.due_reminder(1_010.0, step=16) is None

    first = clock.due_reminder(1_020.0, step=17)
    assert first is not None
    assert "step 17 of 20" in first
    assert "synthesize" in first.lower()

    assert clock.due_reminder(1_100.0, step=18) is None
    assert clock.due_reminder(1_319.9, step=19) is None

    second = clock.due_reminder(1_320.0, step=19)
    assert second is not None
    assert "step 19 of 20" in second


def test_wrap_up_clock_triggers_at_last_5_minutes_on_long_runs() -> None:
    clock = WrapUpClock(started_at=10_000.0, wall_budget_s=3_600.0, step_budget=500)

    assert clock.due_reminder(13_299.0, step=10) is None

    reminder = clock.due_reminder(13_300.0, step=10)
    assert reminder is not None
    assert "5m" in reminder
    assert clock.due_reminder(13_599.0, step=11) is None
    assert clock.due_reminder(13_600.0, step=12) is not None


def test_wrap_up_clock_uses_85_percent_wall_budget_for_shorter_runs() -> None:
    short_clock = WrapUpClock(started_at=500.0, wall_budget_s=120.0, step_budget=None)

    assert short_clock.due_reminder(601.5, step=1) is None
    reminder = short_clock.due_reminder(602.0, step=1)
    assert reminder is not None
    assert "18s" in reminder

    medium_clock = WrapUpClock(started_at=0.0, wall_budget_s=600.0, step_budget=None)
    assert medium_clock.due_reminder(509.0, step=1) is None
    assert medium_clock.due_reminder(510.0, step=1) is not None


def test_progress_ping_clock_90s_first_ping_then_120s_interval() -> None:
    clock = ProgressPingClock(started_at=1_000.0)

    assert not clock.should_ping(1_089.9)
    assert clock.should_ping(1_090.0)

    clock.mark_pinged(1_090.0)
    assert clock.ping_count == 1
    assert clock.last_ping_at == 1_090.0
    assert not clock.should_ping(1_209.9)
    assert clock.should_ping(1_210.0)

    clock.mark_pinged(1_210.0)
    assert clock.ping_count == 2


def test_format_progress_ping_formats_calm_updates() -> None:
    with_tool = format_progress_ping(4, "Read", 95.0)
    assert with_tool == "Still working (1m 35s elapsed, 4 steps completed, last: Read)."

    without_tool = ProgressPingClock.format_progress_ping(1, None, 120.0)
    assert without_tool == "Still working (2m elapsed, 1 step completed)."

    short = format_progress_ping(0, "WebSearch", 45.0)
    assert short == "Still working (45s elapsed, 0 steps completed, last: WebSearch)."


def test_cache_keepalive_tracker_4_5_minute_interval() -> None:
    tracker = CacheKeepaliveTracker()

    assert not tracker.is_due(5_000.0)
    assert tracker.due_at() is None

    tracker.record_activity(5_000.0)
    assert tracker.due_at() == 5_270.0
    assert not tracker.is_due(5_269.9)
    assert tracker.is_due(5_270.0)

    tracker.record_activity(5_270.0)
    assert not tracker.is_due(5_500.0)
    assert tracker.is_due(5_540.0)


def test_loop_guard_integrates_changing_result_progress_cap_and_message_flood(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    with closing(db.connect()) as database:
        guard = LoopGuard(database, None, ExecutionPolicy())

        args = json.dumps({"url": "https://api.example/stream"})
        for idx in range(5):
            assert guard.before("WebFetch", args) is None
            assert guard.after("WebFetch", args, json.dumps({"n": idx}), ok=True) == ""
        nudge = guard.after("WebFetch", args, json.dumps({"n": 5}), ok=True)
        assert "changing output" in nudge
        refusal = guard.before("WebFetch", args)
        assert refusal is not None
        assert not refusal.pause
        assert "Stopped WebFetch" in refusal.output

        guard.record_user_turn()
        for idx in range(19):
            note = guard.after("Read", json.dumps({"path": f"f{idx}.txt"}), f"body-{idx}", ok=True)
            assert note == ""
        cap_note = guard.after("Read", json.dumps({"path": "f19.txt"}), "body-19", ok=True)
        assert "20 consecutive tool calls" in cap_note
        assert guard.before("Read", json.dumps({"path": "f20.txt"})) is not None
        assert guard.before("SendToUser", json.dumps({"content": "Done"})) is None

        guard.record_user_turn()
        for idx in range(7):
            send_args = json.dumps({"content": f"msg {idx}"})
            assert guard.before("SendToUser", send_args) is None
            assert guard.after("SendToUser", send_args, '{"sent":true}', ok=True) == ""
        flood = guard.before("SendToUser", json.dumps({"content": "msg 8"}))
        assert flood is not None
        assert flood.pause is True
        assert flood.summary == MESSAGE_FLOOD_STOPPED


def test_harness_wrap_up_reminder_injected_before_proactive_researcher_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    start_ts = 9_000.0
    clock_now = [start_ts]
    fake_openai = FakeOpenAI()

    fake_openai.reply(ToolCall("RecallMemory", {"query": "q1"}, call_id="c1"))
    fake_openai.reply("## Facts\n- Wrapped up cleanly at 85% budget\n## Couldn't check\n- none")

    def advancing_clock() -> datetime:
        ts = clock_now[0]
        if len(fake_openai.requests) >= 1:
            clock_now[0] = start_ts + 105.0
        return datetime.fromtimestamp(ts, tz=UTC)

    with closing(db.connect()) as database:
        sessions.create_session(
            database, "sess-parent", source="chat", model="gpt-test", now=start_ts
        )
        p_mid = sessions.add_message(
            database, "sess-parent", sessions.Message("user", "Check"), now=start_ts
        )
        parent = tasks.begin(
            database,
            session_id="sess-parent",
            message_id=p_mid,
            instruction="Check",
            trigger="event",
            toolset="proactive",
            owner="test-owner",
            now=start_ts,
        )
        sessions.create_session(
            database, "sess-child", source="chat", model="gpt-test", now=start_ts
        )
        c_mid = sessions.add_message(
            database, "sess-child", sessions.Message("user", "Dig"), now=start_ts
        )
        child = tasks.begin(
            database,
            session_id="sess-child",
            message_id=c_mid,
            instruction="Dig",
            trigger="job",
            toolset="child",
            owner="test-owner",
            parent_id=parent.id,
            subagent_type="proactiveResearcher",
            readonly=True,
            now=start_ts,
        )
        database.execute(
            "UPDATE tasks SET lease_until = ? WHERE id = ?", (start_ts + 300.0, child.id)
        )
        database.commit()

        agent = Agent(
            database,
            fake_openai.client(),
            clock=advancing_clock,
            language_model=config.language_model(),
            profile="dana",
        )
        run = agent.run(
            child.session_id,
            "Dig into updates",
            trigger="job",
            toolset="child",
            parent_id=parent.id,
            subagent_type="proactiveResearcher",
            readonly=True,
            allowed_tools=frozenset({"RecallMemory"}),
            resume_task=child,
        )

        async def drain() -> list[Any]:
            try:
                return [event async for event in run.events]
            finally:
                await agent.aclose()

        events = asyncio.run(drain())
        completed = [event for event in events if isinstance(event, MessageComplete)]
        assert len(completed) == 1
        assert "Wrapped up cleanly" in completed[0].text
        second_request = json.dumps(fake_openai.requests[-1])
        assert "Wrap-up notice" in second_request


def _make_delegations_capture(
    database: Any, now: float
) -> tuple[delegation.Delegations, tasks.Task, list[str]]:
    sessions.create_session(database, "sess-vc", source="chat", model="gpt-test", now=now)
    mid = sessions.add_message(database, "sess-vc", sessions.Message("user", "Verify"), now=now)
    parent = tasks.begin(
        database,
        session_id="sess-vc",
        message_id=mid,
        instruction="Verify",
        trigger="chat",
        toolset="chat",
        owner="test-owner",
        now=now,
    )
    captured: list[str] = []

    def fake_start(
        session_id: str,
        text: str,
        *,
        trigger: Any,
        toolset: str,
        instructions: str,
        model_text: str | None = None,
        parent_id: str,
        delegation_key: str,
        allowed_tools: frozenset[str],
        subagent_type: str,
        description: str,
        readonly: bool,
        pictures: Any,
    ) -> None:
        del trigger, instructions, model_text, allowed_tools, pictures
        captured.append(text)
        sessions.create_session(database, session_id, source="chat", model="gpt-test", now=now)
        child_mid = sessions.add_message(
            database, session_id, sessions.Message("user", text), now=now
        )
        child = tasks.begin(
            database,
            session_id=session_id,
            message_id=child_mid,
            instruction=text,
            trigger="job",
            toolset=toolset,
            owner="test-owner",
            parent_id=parent_id,
            delegation_key=delegation_key,
            subagent_type=subagent_type,
            description=description,
            readonly=readonly,
            now=now,
        )
        tasks.finish(database, child, "completed", result="All checks passed.", now=now + 1)

    delegations = delegation.Delegations(
        database,
        start=fake_start,
        now=lambda: now,
        stop=lambda _id: None,
        steer=lambda _id, _msg: None,
    )
    return delegations, parent, captured


def test_verification_criteria_schema_and_delegation_wiring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    task_schema = next(tool for tool in definitions("chat") if tool["name"] == "Task")
    parameters: Any = task_schema["parameters"]
    assert isinstance(parameters, dict)
    assert "verification_criteria" in parameters["properties"]

    now = 3_000.0
    with closing(db.connect()) as database:
        delegations, parent, captured = _make_delegations_capture(database, now)
        offered = frozenset(tools_in("chat"))
        memory = MemoryStore(clock=lambda: datetime.fromtimestamp(now, tz=UTC))
        ctx = ToolContext(
            session_id=parent.session_id,
            memory=memory,
            database=database,
            catalog=CatalogContext(offered=offered),
            run_state=RunContext(task=parent, tool_call_id="vc-1"),
        )
        criteria = "1. Run pytest\n2. Quote passing count"
        raw = asyncio.run(
            delegations.invoke(
                "Task",
                {
                    "subagent_type": "executor",
                    "description": "Verify build",
                    "prompt": "Check the build status.",
                    "verification_criteria": f"  {criteria}  ",
                },
                ctx,
            )
        )
        result = json.loads(raw)
        assert "error" not in result, result
        assert len(captured) == 1
        assert f"<verification_criteria>\n{criteria}\n</verification_criteria>" in captured[0]
        assert "Before you finish, run every check above." in captured[0]

        bad_ctx = ToolContext(
            session_id=parent.session_id,
            memory=memory,
            database=database,
            catalog=CatalogContext(offered=offered),
            run_state=RunContext(task=parent, tool_call_id="vc-2"),
        )
        invalid = json.loads(
            asyncio.run(
                delegations.invoke(
                    "Task",
                    {
                        "subagent_type": "executor",
                        "description": "Verify build",
                        "prompt": "Check the build status.",
                        "verification_criteria": ["not", "a", "string"],
                    },
                    bad_ctx,
                )
            )
        )
        assert "verification_criteria must be one string" in invalid["error"]
