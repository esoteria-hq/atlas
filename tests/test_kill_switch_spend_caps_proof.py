"""Deterministic Before-vs-After proof simulations for Feature #5:
1. Runaway overnight loop (50 calls x $0.25 = $12.50 uncapped vs $2.00 hourly cap = $10.50 saved).
2. Global emergency stop (live/queued task halt, 0 further tool calls, 0 further reservations,
   survives fresh DB connection / restart)."""

import asyncio
import sqlite3
import uuid
from collections.abc import AsyncIterator
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from atlas import config, paths
from atlas.harness import run_admission
from atlas.harness.agent import Agent
from atlas.harness.events import RunEvent
from atlas.memory.store import MemoryStore
from atlas.store import allowances, db, emergency_stop, model_holds, sessions, tasks, usage
from atlas.tools.action_decision import before_a_call, levels
from atlas.tools.action_decision.decision import Refused, RunsNow
from atlas.tools.tool_context import RunContext, ToolContext
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold


@dataclass(frozen=True)
class OvernightLoopOutcome:
    attempted_calls: int
    executed_calls: int
    blocked_calls: int
    total_spent_usd: float
    hold_kind: str | None
    hold_resets_at: float | None
    resumed_after_rollover: bool


def _simulate_overnight_loop(
    *,
    hourly_cap_usd: float | None,
    total_calls: int = 50,
    cost_per_call: float = 0.25,
) -> OvernightLoopOutcome:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    if hourly_cap_usd is None:
        paths.config_file().write_text("execution: {}\n")
    else:
        paths.config_file().write_text(f"execution:\n  hourly_spend_cap_usd: {hourly_cap_usd}\n")

    clock = MovableClock(datetime(2026, 12, 10, 1, 0, tzinfo=UTC))
    executed = 0
    blocked = 0
    total_spent = 0.0

    with closing(db.connect()) as database:
        # Clean spend tables so before/after runs in the same test are isolated.
        database.execute("DELETE FROM usage")
        database.execute("DELETE FROM call_allowances")
        database.execute("DELETE FROM model_problem")

        session_id = uuid.uuid4().hex
        sessions.create_session(
            database, session_id, source="job", model="gpt-6-luna", now=clock().timestamp()
        )
        scope = allowances.ExecutionAllowance(database, None, clock)

        for _ in range(total_calls):
            try:
                reservation = allowances.reserve(cost_per_call, profile=scope)
            except allowances.SpendLimitExceeded:
                blocked += 1
                clock.now += timedelta(seconds=5)
                continue
            allowances.settle(reservation, cost_per_call)
            usage.record_usage(
                database,
                session_id,
                task="run",
                model="gpt-6-luna",
                usage=usage.Usage(input_tokens=2000, output_tokens=500, cost_usd=cost_per_call),
                now=clock().timestamp(),
                call_id=None,
            )
            executed += 1
            total_spent += cost_per_call
            clock.now += timedelta(seconds=5)

        hold = model_holds.raised(database, now=clock().timestamp())
        hold_kind = hold.kind if hold else None
        hold_resets_at = hold.resets_at if hold else None

        resumed = False
        if hold_resets_at is not None:
            clock.now = datetime.fromtimestamp(hold_resets_at, UTC)
            model_holds.try_again(database, now=clock().timestamp())
            if model_holds.problem(database) is None:
                res = allowances.reserve(cost_per_call, profile=scope)
                if res is not None:
                    allowances.settle(res, cost_per_call)
                    resumed = True

    return OvernightLoopOutcome(
        attempted_calls=total_calls,
        executed_calls=executed,
        blocked_calls=blocked,
        total_spent_usd=round(total_spent, 2),
        hold_kind=hold_kind,
        hold_resets_at=hold_resets_at,
        resumed_after_rollover=resumed,
    )


def test_proof_before_vs_after_runaway_overnight_loop() -> None:
    before = _simulate_overnight_loop(hourly_cap_usd=None)
    after = _simulate_overnight_loop(hourly_cap_usd=2.0)

    assert before.executed_calls == 50
    assert before.blocked_calls == 0
    assert before.total_spent_usd == 12.50
    assert before.hold_kind is None

    assert after.executed_calls == 8
    assert after.blocked_calls == 42
    assert after.total_spent_usd == 2.00
    assert after.hold_kind == "spend_limit"
    assert after.hold_resets_at is not None
    assert after.resumed_after_rollover is True

    saved_usd = round(before.total_spent_usd - after.total_spent_usd, 2)
    saved_pct = round(100.0 * saved_usd / before.total_spent_usd, 1)
    assert saved_usd == 10.50
    assert saved_pct == 84.0


def _seed_task(database: sqlite3.Connection, *, status: str, now: float) -> tasks.Task:
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=now)
    msg_id = sessions.add_message(
        database, session_id, sessions.Message("user", "Run job"), now=now
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction="Run job",
        trigger="chat",
        toolset="chat",
        owner="engine",
        now=now,
    )
    if status == "ready":
        database.execute(
            "UPDATE tasks SET status='ready', owner=NULL, lease_until=0 WHERE id=?",
            (task.id,),
        )
    found = tasks.find(database, task.id)
    assert found is not None
    return found


async def _drain(events: AsyncIterator[RunEvent]) -> list[RunEvent]:
    return [event async for event in events]


@pytest.mark.anyio
async def test_proof_before_vs_after_emergency_stop_halts_work_across_restart(
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = MovableClock(datetime(2026, 12, 10, 2, 0, tzinfo=UTC))
    now = clock().timestamp()
    hold_1, hold_2 = Hold(), Hold()
    fake_openai.reply("Streaming 1", hold_1)
    fake_openai.reply("Streaming 2", hold_2)

    async def allow_all(_name: str, _parsed: dict[str, object], ctx: ToolContext) -> ToolContext:
        return ctx

    monkeypatch.setattr(levels, "_gate", allow_all)

    with closing(db.connect()) as database:
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=clock,
        )
        run_1 = agent.run("proof-live-1", "Run job 1", trigger="chat", toolset="chat")
        run_2 = agent.run("proof-live-2", "Run job 2", trigger="chat", toolset="chat")
        t1 = asyncio.ensure_future(_drain(run_1.events))
        t2 = asyncio.ensure_future(_drain(run_2.events))
        await asyncio.to_thread(hold_1.wait_reached)
        await asyncio.to_thread(hold_2.wait_reached)

        live_1 = tasks.current(database, "proof-live-1")
        live_2 = tasks.current(database, "proof-live-2")
        assert live_1 is not None and live_2 is not None
        queued_1 = _seed_task(database, status="ready", now=now)
        queued_2 = _seed_task(database, status="ready", now=now)

        context = ToolContext(
            live_1.session_id,
            MemoryStore(session_id=live_1.session_id, clock=clock),
            database,
            clock=clock,
            run_state=RunContext(task=live_1),
        )
        scope = allowances.ExecutionAllowance(database, None, clock)

        # Before emergency stop: tool call and model reservation both succeed.
        before_tool = await before_a_call.decide_call("ReadFile", {"path": "README.md"}, context)
        assert isinstance(before_tool, RunsNow)
        before_res = allowances.reserve(0.10, profile=scope)
        assert before_res is not None
        allowances.settle(before_res, 0.10)

        # Engage global emergency stop + cancel live RunControls.
        state, stopped_ids = emergency_stop.engage(
            database, reason="Proof halt", engaged_by="operator", now=now + 1
        )
        live_cancelled = agent.stop_all()

        assert state.active is True
        assert set(stopped_ids) == {live_1.id, live_2.id, queued_1.id, queued_2.id}
        assert live_cancelled == 2
        assert run_1.control.stop_requested is True
        assert run_2.control.stop_requested is True
        hold_1.release()
        hold_2.release()
        await asyncio.gather(t1, t2)
        await agent.aclose()

        # After emergency stop: 0 further tool calls, 0 further reservations, 0 new admissions.
        assert await _allowed_tool_calls(context, attempts=5) == 0
        assert _granted_reservations(scope, attempts=5) == 0

        extra_task = _seed_task(database, status="running", now=now + 2)
        assert run_admission.not_started(database, extra_task, now=now + 2, resumed=False) == (
            "emergency_stopped"
        )

    await _assert_halt_persists_after_restart(
        clock=clock,
        sample_task=live_1,
        stopped_task_ids=(live_1.id, live_2.id, queued_1.id, queued_2.id),
    )


async def _allowed_tool_calls(context: ToolContext, *, attempts: int) -> int:
    allowed = 0
    for _ in range(attempts):
        decision = await before_a_call.decide_call("ReadFile", {"path": "README.md"}, context)
        if not isinstance(decision, Refused):
            allowed += 1
    return allowed


def _granted_reservations(scope: allowances.ExecutionAllowance, *, attempts: int) -> int:
    granted = 0
    for _ in range(attempts):
        try:
            allowances.reserve(0.10, profile=scope)
            granted += 1
        except allowances.EmergencyStopActive:
            pass
    return granted


async def _assert_halt_persists_after_restart(
    *,
    clock: MovableClock,
    sample_task: tasks.Task,
    stopped_task_ids: tuple[str, ...],
) -> None:
    with closing(db.connect()) as restarted_db:
        assert emergency_stop.is_active(restarted_db) is True
        restarted_scope = allowances.ExecutionAllowance(restarted_db, None, clock)
        with pytest.raises(allowances.EmergencyStopActive, match="Proof halt"):
            allowances.reserve(0.10, profile=restarted_scope)

        restarted_context = ToolContext(
            sample_task.session_id,
            MemoryStore(session_id=sample_task.session_id, clock=clock),
            restarted_db,
            clock=clock,
            run_state=RunContext(task=sample_task),
        )
        restarted_decision = await before_a_call.decide_call(
            "ReadFile", {"path": "README.md"}, restarted_context
        )
        assert isinstance(restarted_decision, Refused)
        assert "Proof halt" in restarted_decision.output

        for task_id in stopped_task_ids:
            found = tasks.find(restarted_db, task_id)
            assert found is not None
            assert found.status == "stopped"
