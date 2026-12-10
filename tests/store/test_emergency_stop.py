"""Persistent global emergency stop: atomic task halting, live cancellation, restart
persistence, boundary refusals, and CLI controls."""

import asyncio
import sqlite3
import uuid
from collections.abc import AsyncIterator
from contextlib import closing
from datetime import UTC, date, datetime

import pytest

from atlas import cli, config, paths
from atlas.api.coordinator import Coordinator
from atlas.api.rounds import Rounds
from atlas.harness import run_admission
from atlas.harness.agent import Agent
from atlas.harness.events import RunEvent
from atlas.harness.model_errors import ModelError
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.integrations.providers import Providers
from atlas.memory.store import MemoryStore
from atlas.proactive.worker import Worker
from atlas.store import allowances, db, emergency_stop, sessions, tasks
from atlas.tools.action_decision import before_a_call
from atlas.tools.action_decision.decision import Refused
from atlas.tools.tool_context import RunContext, ToolContext
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold

NOW = 1791532800.0


def _make_task(
    database: sqlite3.Connection,
    *,
    status: str = "running",
    parent_id: str | None = None,
    owner: str = "engine-1",
) -> tasks.Task:
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
    msg_id = sessions.add_message(
        database, session_id, sessions.Message("user", "Do work"), now=NOW
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction="Do work",
        trigger="chat",
        toolset="chat",
        owner=owner,
        now=NOW,
        parent_id=parent_id,
    )
    if status == "ready":
        database.execute(
            "UPDATE tasks SET status='ready', owner=NULL, lease_until=0 WHERE id=?",
            (task.id,),
        )
    elif status == "waiting":
        tasks.finish(database, task, "waiting", now=NOW, wait_reason="answer")
    elif status == "completed":
        tasks.finish(database, task, "completed", now=NOW, result="done")
    found = tasks.find(database, task.id)
    assert found is not None
    return found


def test_engage_stops_all_unfinished_tasks_and_persists_across_reconnect() -> None:
    with closing(db.connect()) as database:
        running = _make_task(database, status="running")
        child = _make_task(database, status="running", parent_id=running.id)
        ready = _make_task(database, status="ready")
        waiting = _make_task(database, status="waiting")
        completed = _make_task(database, status="completed")

        assert not emergency_stop.is_active(database)

        state, stopped_ids = emergency_stop.engage(
            database,
            reason="Runaway loop detected",
            engaged_by="operator",
            now=NOW + 10,
        )

        assert state.active is True
        assert state.reason == "Runaway loop detected"
        assert state.engaged_by == "operator"
        assert state.engaged_at == NOW + 10
        assert state.released_at is None
        assert set(stopped_ids) == {running.id, child.id, ready.id, waiting.id}

        for task_id in (running.id, child.id, ready.id, waiting.id):
            found = tasks.find(database, task_id)
            assert found is not None
            assert found.status == "stopped"
            assert bool(found.stop_requested) is True

        done = tasks.find(database, completed.id)
        assert done is not None
        assert done.status == "completed"

        state_again, stopped_again = emergency_stop.engage(
            database,
            reason="Still stopped",
            engaged_by="operator",
            now=NOW + 20,
        )
        assert state_again.active is True
        assert stopped_again == []

    # Fresh connection simulates an engine restart.
    with closing(db.connect()) as reopened:
        persisted = emergency_stop.status(reopened)
        assert persisted.active is True
        assert persisted.reason == "Still stopped"
        assert emergency_stop.is_active(reopened) is True

        released = emergency_stop.release(reopened, now=NOW + 30)
        assert released.active is False
        assert released.released_at == NOW + 30
        assert emergency_stop.is_active(reopened) is False


@pytest.mark.anyio
async def test_emergency_stop_blocks_tools_allowances_transport_and_admission(
    fake_openai: FakeOpenAI,
) -> None:
    clock = MovableClock(datetime(2026, 12, 10, 8, 0, tzinfo=UTC))
    with closing(db.connect()) as database:
        task = _make_task(database, status="running")
        emergency_stop.engage(database, reason="Maintenance halt", engaged_by="cli", now=NOW)

        context = ToolContext(
            task.session_id,
            MemoryStore(session_id=task.session_id, clock=clock),
            database,
            clock=clock,
            run_state=RunContext(task=task),
        )
        decision = await before_a_call.decide_call("WebSearch", {"query": "atlas"}, context)
        assert isinstance(decision, Refused)
        assert "Emergency stop is active: Maintenance halt" in decision.output

        scope = allowances.ExecutionAllowance(database, None, clock)
        with pytest.raises(allowances.EmergencyStopActive, match="Maintenance halt"):
            allowances.reserve(0.10, profile=scope)
        (allowance_rows,) = database.execute("SELECT COUNT(*) FROM call_allowances").fetchone()
        assert allowance_rows == 0

        transport = OpenAITransport(
            fake_openai.client(),
            model=config.language_model().model,
            profile="dana",
            database=database,
            clock=clock,
        )
        request = ModelRequest(
            instructions="Say hello",
            history=(sessions.Message("user", "Hello"),),
            effort="low",
            answer_tokens=256,
            cache_scope="test",
            runs_own=True,
        )
        with pytest.raises(ModelError, match="Emergency stop is active: Maintenance halt"):
            await transport.reply(request)
        assert fake_openai.requests == []

        new_task = _make_task(database, status="running")
        why = run_admission.not_started(database, new_task, now=NOW + 5, resumed=False)
        assert why == "emergency_stopped"
        found = tasks.find(database, new_task.id)
        assert found is not None
        assert found.status == "stopped"
        assert bool(found.stop_requested) is True

        resumed_task = _make_task(database, status="running")
        why_resumed = run_admission.not_started(database, resumed_task, now=NOW + 6, resumed=True)
        assert why_resumed == "emergency_stopped"

        emergency_stop.release(database, now=NOW + 10)
        reservation = allowances.reserve(0.10, profile=scope)
        assert reservation is not None
        allowances.settle(reservation, 0.10)


async def _drain(events: AsyncIterator[RunEvent]) -> list[RunEvent]:
    return [event async for event in events]


@pytest.mark.anyio
async def test_agent_stop_all_cancels_every_live_run_control(fake_openai: FakeOpenAI) -> None:
    clock = MovableClock(datetime(2026, 12, 10, 8, 0, tzinfo=UTC))
    hold_1, hold_2 = Hold(), Hold()
    fake_openai.reply("Working 1", hold_1)
    fake_openai.reply("Working 2", hold_2)
    with closing(db.connect()) as database:
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=clock,
        )
        run_1 = agent.run("sess-stop-1", "Task 1", trigger="chat", toolset="chat")
        run_2 = agent.run("sess-stop-2", "Task 2", trigger="chat", toolset="chat")
        t1 = asyncio.ensure_future(_drain(run_1.events))
        t2 = asyncio.ensure_future(_drain(run_2.events))
        await asyncio.to_thread(hold_1.wait_reached)
        await asyncio.to_thread(hold_2.wait_reached)

        stopped = agent.stop_all()

        assert stopped == 2
        assert run_1.control.stop_requested is True
        assert run_2.control.stop_requested is True
        hold_1.release()
        hold_2.release()
        await asyncio.gather(t1, t2)
        await agent.aclose()


@pytest.mark.anyio
async def test_background_loops_skip_work_while_emergency_stopped(fake_openai: FakeOpenAI) -> None:
    clock = MovableClock(datetime(2026, 12, 10, 10, 0, tzinfo=UTC))
    paths.config_file().write_text("timezone: UTC\n")
    with closing(db.connect()) as database:
        agent = Agent(
            database,
            fake_openai.client(),
            language_model=config.language_model(),
            profile="dana",
            clock=clock,
        )
        emergency_stop.engage(database, reason="Pause all loops", engaged_by="cli", now=NOW)

        Rounds(agent, database, devices=None).tick(clock().timestamp())
        Coordinator(agent, database).tick(clock().timestamp())

        ran: list[str] = []
        worker = Worker(
            database,
            Providers(),
            clock,
            kinds={},
            ran=lambda: ran.append("ran"),
        )
        await worker.look()
        assert ran == []


def test_cli_emergency_stop_engage_status_and_resume(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with closing(db.connect()) as database:
        _make_task(database, status="running")
        _make_task(database, status="ready")

    cli.main(["emergency-stop", "--reason", "Overnight halt"])
    out = capsys.readouterr().out
    assert "ENGAGED" in out
    assert "Overnight halt" in out
    assert "Stopped 2 task(s)." in out

    cli.main(["emergency-stop", "--status"])
    status_out = capsys.readouterr().out
    assert "Emergency stop: ACTIVE" in status_out
    assert "Reason: Overnight halt" in status_out
    assert "Hourly spend (rolling 1h):" in status_out
    assert "Daily spend (rolling 24h):" in status_out

    cli.main(["emergency-stop", "--resume"])
    resume_out = capsys.readouterr().out
    assert "released" in resume_out.lower()

    with closing(db.connect()) as database:
        assert emergency_stop.is_active(database) is False


@pytest.mark.anyio
async def test_forget_everything_keeps_active_emergency_stop() -> None:
    from atlas.store.forget_everything import forget_everything

    class _NoopStopping:
        async def forget_session(self, session_id: str) -> None:
            _ = session_id

        async def delete_routine(self, routine_id: str) -> None:
            _ = routine_id

    with closing(db.connect()) as database:
        emergency_stop.engage(database, reason="Keep halted", engaged_by="api", now=NOW)
        await forget_everything(
            database,
            _NoopStopping(),
            now=NOW + 5,
            today=date(2026, 12, 10),
            profile="dana",
        )
        state = emergency_stop.status(database)
        assert state.active is True
        assert state.reason == "Keep halted"
