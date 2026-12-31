"""Backend chat reliability: clean context-limit stop without restart, SendToUser end_turn
behavior with mid-turn correction override, delta-only prompt guidance, and phase-accurate
status-line refresh on mid-turn corrections."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest

from atlas.harness import chat_sections, loop
from atlas.harness.compression import Compaction, CompressionPlan, Compressor
from atlas.harness.control import RunControl
from atlas.harness.events import CorrectionTaken, MessageComplete, Thinking, ToolStart
from atlas.harness.model_errors import ContextOverflow, InputTooLarge, ModelError
from atlas.harness.openai_stream_events import ModelReply, StreamPart
from atlas.harness.openai_transport import ModelRequest, OpenAITransport
from atlas.harness.status_line_text import STATUS_LINE_PROMPT, build_status_input
from atlas.harness.status_lines import StatusLineDirector, StatusLineRuntime, StatusUpdate
from atlas.memory.store import MemoryStore
from atlas.one_off_tasks import OneOffTasks
from atlas.store import db, sessions, tasks
from atlas.store.sessions import Message, ToolCall, add_message, create_session
from atlas.store.usage import Usage
from atlas.tools.registry import SEND_TO_USER, ToolContext, ToolOutcome, assemble_tools


class _ScriptedTransport:
    model = "gpt-5"
    reports_events = False

    def __init__(self, steps: list[ModelReply | Exception]) -> None:
        self._steps = list(steps)
        self.requests: list[ModelRequest] = []

    def uses_background_model(self) -> bool:
        return False

    def uses_subagent_model(self) -> bool:
        return False

    def usable_tokens(self, answer_tokens: int, reasoning_tokens: int) -> int:
        return 100_000

    async def stream(
        self, request: ModelRequest, *, heard: Callable[[float], None] | None = None
    ) -> AsyncIterator[StreamPart]:
        del heard
        self.requests.append(request)
        step = self._steps.pop(0)
        if isinstance(step, Exception):
            raise step
        yield step


class _StubCompressor:
    def __init__(
        self,
        *,
        overflow_plan: CompressionPlan | None,
        compress_result: Compaction | Exception | None = None,
    ) -> None:
        self._overflow_plan = overflow_plan
        self._compress_result = compress_result
        self.compress_calls = 0

    def plan(
        self, session_id: str, *, overflowed: bool = False, request: ModelRequest | None = None
    ) -> CompressionPlan | None:
        return self._overflow_plan if overflowed else None

    def plan_early(
        self, session_id: str, *, request: ModelRequest | None = None
    ) -> CompressionPlan | None:
        return None

    def try_prune(self, session_id: str, plan: CompressionPlan) -> bool:
        return False

    async def compress(self, session_id: str, plan: CompressionPlan) -> Compaction | None:
        self.compress_calls += 1
        if isinstance(self._compress_result, Exception):
            raise self._compress_result
        return self._compress_result


def _dummy_plan(session_id: str, database: sqlite3.Connection) -> CompressionPlan:
    stored = sessions.active_history(database, session_id)
    return CompressionPlan(
        compacted=stored,
        previous_summary=None,
        revision=None,
        trigger="overflow",
        input_tokens=150_000,
        limit=100_000,
    )


def _make_run(
    conn: sqlite3.Connection,
    session_id: str,
    transport: _ScriptedTransport,
    *,
    compressor: _StubCompressor,
    instruction: str = "Summarize the Q4 deal notes",
    tool_answers: loop.ToolAnswers | None = None,
) -> tuple[loop.RunContext, tasks.Task]:
    now_dt = datetime(2026, 12, 16, 18, 0, tzinfo=UTC)
    now_ts = now_dt.timestamp()
    create_session(conn, session_id, source="chat", model="gpt-5", now=now_ts)
    msg_id = add_message(conn, session_id, Message("user", instruction), now=now_ts)
    task = tasks.begin(
        conn,
        session_id=session_id,
        message_id=msg_id,
        instruction=instruction,
        trigger="chat",
        toolset="chat",
        owner="engine-1",
        now=now_ts,
    )
    tools, catalog_tools = assemble_tools("chat")
    tool_context = ToolContext(session_id, MemoryStore(), conn)
    tool_context = replace(
        tool_context,
        catalog=replace(tool_context.catalog, tool_catalog=catalog_tools),
        run_state=replace(tool_context.run_state, trigger="chat", task=task),
    )
    run = loop.RunContext(
        connection=conn,
        transport=cast(OpenAITransport, transport),
        session_id=session_id,
        instructions="Test chat instructions",
        tools=tools,
        effort="low",
        clock=lambda: now_dt,
        zone=None,
        tool_context=tool_context,
        control=RunControl(),
        compressor=cast(Compressor, compressor),
        tool_answers=tool_answers,
    )
    return run, task


@pytest.mark.anyio
async def test_context_overflow_after_failed_compression_stops_cleanly_without_restart() -> None:
    with closing(db.connect()) as conn:
        transport = _ScriptedTransport(
            [
                ContextOverflow(
                    "context_length_exceeded: 204800 tokens > 128000 maximum",
                    status=500,
                    retryable=True,
                )
            ]
        )
        run, task = _make_run(
            conn,
            "s-overflow-fail",
            transport,
            compressor=_StubCompressor(overflow_plan=None),
        )
        run.compressor = cast(
            Compressor,
            _StubCompressor(
                overflow_plan=_dummy_plan("s-overflow-fail", conn),
                compress_result=ModelError("summary HTTP 500", status=500, retryable=False),
            ),
        )

        events = [event async for event in loop.run_turns(run)]

        assert len(transport.requests) == 1
        complete = [event for event in events if isinstance(event, MessageComplete)]
        assert len(complete) == 1
        assert complete[0].status == "error"
        assert complete[0].retry_after is None
        assert complete[0].reason == "other"
        error_text = complete[0].error
        assert error_text is not None
        assert "context limit" in error_text.lower()
        assert "new chat" in error_text.lower()
        assert "Compression failed after provider overflow" not in error_text
        assert "context_length_exceeded" not in error_text
        stored = tasks.find(conn, task.id)
        assert stored is not None and stored.wait_reason == "context"


@pytest.mark.anyio
async def test_context_overflow_when_compression_returns_none_stops_without_extra_call() -> None:
    with closing(db.connect()) as conn:
        transport = _ScriptedTransport(
            [
                ContextOverflow("prompt is too long: 210000 tokens > 200000 maximum", status=400),
                ModelReply(text="Should never be called", usage=Usage(), model="gpt-5"),
            ]
        )
        run, task = _make_run(
            conn,
            "s-overflow-none",
            transport,
            compressor=_StubCompressor(overflow_plan=None),
        )
        compressor = _StubCompressor(
            overflow_plan=_dummy_plan("s-overflow-none", conn),
            compress_result=None,
        )
        run.compressor = cast(Compressor, compressor)

        events = [event async for event in loop.run_turns(run)]

        assert compressor.compress_calls == 1
        assert len(transport.requests) == 1
        complete = [event for event in events if isinstance(event, MessageComplete)]
        assert len(complete) == 1
        assert complete[0].status == "error"
        assert complete[0].reason == "other"
        error_text = complete[0].error
        assert error_text is not None
        assert "context limit" in error_text.lower()
        assert "210000" not in error_text
        stored = tasks.find(conn, task.id)
        assert stored is not None and stored.wait_reason == "context"


@pytest.mark.anyio
async def test_input_too_large_never_defers_even_when_marked_retryable() -> None:
    with closing(db.connect()) as conn:
        transport = _ScriptedTransport(
            [InputTooLarge("raw_input_exceeded: 999999 bytes", status=429, retryable=True)]
        )
        run, task = _make_run(
            conn,
            "s-input-large",
            transport,
            compressor=_StubCompressor(overflow_plan=None),
        )

        events = [event async for event in loop.run_turns(run)]

        assert len(transport.requests) == 1
        complete = [event for event in events if isinstance(event, MessageComplete)]
        assert len(complete) == 1
        assert complete[0].status == "error"
        assert complete[0].retry_after is None
        assert complete[0].reason == "model_busy"
        error_text = complete[0].error
        assert error_text is not None
        assert "context limit" in error_text.lower()
        assert "raw_input_exceeded" not in error_text
        stored = tasks.find(conn, task.id)
        assert stored is not None and stored.wait_reason == "context"


@pytest.mark.anyio
async def test_preserved_atlas_context_messages_pass_through_cleanly() -> None:
    expected = (
        "This conversation is too long for Atlas to take in at once. Start a new chat, or ask "
        "about a smaller part of it."
    )
    with closing(db.connect()) as conn:
        transport = _ScriptedTransport([ContextOverflow(expected, status=400)])
        run, task = _make_run(
            conn,
            "s-preserved-context",
            transport,
            compressor=_StubCompressor(overflow_plan=None),
        )

        events = [event async for event in loop.run_turns(run)]

        complete = [event for event in events if isinstance(event, MessageComplete)]
        assert len(complete) == 1
        assert complete[0].status == "error"
        assert complete[0].error == expected
        stored = tasks.find(conn, task.id)
        assert stored is not None and stored.wait_reason == "context"


@pytest.mark.anyio
async def test_send_to_user_end_turn_completes_cleanly_in_one_call() -> None:
    with closing(db.connect()) as conn:
        sent: list[str] = []

        def answer_tool(name: str, raw_args: str) -> ToolOutcome:
            assert name == SEND_TO_USER
            parsed = json.loads(raw_args)
            sent.append(parsed["content"])
            return ToolOutcome(
                json.dumps({"sent": True, "turn": "ended"}),
                summary="Sent",
                ok=True,
                ends_run=bool(parsed.get("end_turn")),
            )

        transport = _ScriptedTransport(
            [
                ModelReply(
                    text="",
                    tool_calls=[
                        ToolCall(
                            "call-1",
                            SEND_TO_USER,
                            json.dumps({"content": "Acme renews on March 15.", "end_turn": True}),
                        )
                    ],
                    usage=Usage(input_tokens=50, output_tokens=20),
                    model="gpt-5",
                ),
                ModelReply(text="Extra call must not happen", usage=Usage(), model="gpt-5"),
            ]
        )
        run, _ = _make_run(
            conn,
            "s-end-turn",
            transport,
            compressor=_StubCompressor(overflow_plan=None),
            tool_answers=answer_tool,
        )

        events = [event async for event in loop.run_turns(run)]

        assert len(transport.requests) == 1
        assert sent == ["Acme renews on March 15."]
        complete = [event for event in events if isinstance(event, MessageComplete)]
        assert len(complete) == 1 and complete[0].status == "complete"


@pytest.mark.anyio
async def test_mid_turn_correction_overrides_end_turn_and_never_drops_follow_up() -> None:
    with closing(db.connect()) as conn:
        sent: list[str] = []
        correction_futures: list[asyncio.Future[int]] = []

        transport = _ScriptedTransport(
            [
                ModelReply(
                    text="",
                    tool_calls=[
                        ToolCall(
                            "call-1",
                            SEND_TO_USER,
                            json.dumps({"content": "Acme renews in March.", "end_turn": True}),
                        )
                    ],
                    usage=Usage(input_tokens=50, output_tokens=20),
                    model="gpt-5",
                ),
                ModelReply(
                    text="",
                    tool_calls=[
                        ToolCall(
                            "call-2",
                            SEND_TO_USER,
                            json.dumps({"content": "Globex renews in May.", "end_turn": True}),
                        )
                    ],
                    usage=Usage(input_tokens=80, output_tokens=20),
                    model="gpt-5",
                ),
            ]
        )

        run, _ = _make_run(
            conn,
            "s-override",
            transport,
            compressor=_StubCompressor(overflow_plan=None),
        )

        def answer_tool(name: str, raw_args: str) -> ToolOutcome:
            assert name == SEND_TO_USER
            parsed = json.loads(raw_args)
            sent.append(parsed["content"])
            if len(sent) == 1:
                run.owes_send = "stale reminder"
                correction = run.control.correct("Also check Globex")
                correction_futures.append(correction.taken)
            return ToolOutcome(
                json.dumps({"sent": True, "turn": "ended"}),
                summary="Sent",
                ok=True,
                ends_run=bool(parsed.get("end_turn")),
            )

        run.tool_answers = answer_tool
        events = [event async for event in loop.run_turns(run)]

        assert len(transport.requests) == 2
        assert sent == ["Acme renews in March.", "Globex renews in May."]
        taken = [event for event in events if isinstance(event, CorrectionTaken)]
        assert len(taken) == 1 and taken[0].text == "Also check Globex"
        assert (
            correction_futures[0].done() and correction_futures[0].result() == taken[0].message_id
        )
        assert run.owes_send == ""
        second_history = [msg.content for msg in transport.requests[1].history]
        assert any("Also check Globex" in content for content in second_history)


def test_how_a_turn_works_guides_delta_only_post_progress_updates() -> None:
    section = chat_sections.HOW_A_TURN_WORKS
    assert "only what is new" in section.lower()
    assert "never repeat" in section.lower()
    assert "mid-turn" in section.lower()
    assert "even a quick lookup" not in section.lower()
    assert "second acknowledgement" in section.lower()
    assert "ready answer first" in section.lower()


def test_quick_weather_lookup_does_not_count_toward_delegation_nudge() -> None:
    from types import SimpleNamespace
    from typing import cast

    from atlas.harness import after_step
    from atlas.harness.loop import RunContext

    run = cast(
        RunContext,
        SimpleNamespace(
            tool_context=SimpleNamespace(
                run=SimpleNamespace(kind=SimpleNamespace(own_conversation=True, name="chat"))
            ),
            handed_off=False,
            own_rounds=0,
            delegate_note="",
        ),
    )
    assert after_step.nudge(run, ["GetWeather"], started=False) is False
    assert run.own_rounds == 0
    assert run.delegate_note == ""
    assert after_step.nudge(run, ["WebSearch"], started=False) is True
    assert run.own_rounds == 1
    assert run.delegate_note == ""
    assert after_step.nudge(run, ["WebFetch"], started=False) is True
    assert run.own_rounds == 2
    assert run.delegate_note != ""


class _FakeClock:
    def __init__(self, start: float = 1_700_000_000.0) -> None:
        self._now = datetime.fromtimestamp(start, tz=UTC)

    def __call__(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)


@dataclass
class _ScheduledTimer:
    fire_at: float
    callback: Callable[[], None]
    cancelled: bool = False

    def cancel(self) -> None:
        self.cancelled = True


class _FakeScheduler:
    def __init__(self, clock: _FakeClock) -> None:
        self._clock = clock
        self._timers: list[_ScheduledTimer] = []

    def __call__(self, delay: float, callback: Callable[[], None]) -> _ScheduledTimer:
        timer = _ScheduledTimer(self._clock().timestamp() + max(0.0, delay), callback)
        self._timers.append(timer)
        return timer


@dataclass
class _SideTransport:
    replies: list[str | Exception] = field(default_factory=list[str | Exception])
    requests: list[ModelRequest] = field(default_factory=list[ModelRequest])

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        if not self.replies:
            raise ModelError("unavailable", retryable=False)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return ModelReply(text=item, usage=Usage(), model="gpt-5-mini")


@pytest.mark.anyio
async def test_correction_clears_stale_thought_marks_dirty_and_unblocks_new_tool_status() -> None:
    with closing(db.connect()) as conn:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _SideTransport(
            replies=[
                json.dumps({"status": "is checking Acme's renewal"}),
                ModelError("temporary side failure", retryable=False),
            ]
        )
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            conn,
            transport,
            StatusLineRuntime(
                effort="none",
                clock=clock,
                on_status=lambda _sid, update: emitted.append(update),
                one_offs=one_offs,
                schedule=scheduler,
            ),
        )
        now = clock().timestamp()
        create_session(conn, "s-status", source="chat", model="gpt-5", now=now)
        msg_id = add_message(conn, "s-status", Message("user", "Check Acme's renewal"), now=now)
        task = tasks.begin(
            conn,
            session_id="s-status",
            message_id=msg_id,
            instruction="Check Acme's renewal",
            trigger="chat",
            toolset="chat",
            owner="engine-1",
            now=now,
        )

        director.start(task)
        for _ in range(5):
            await asyncio.sleep(0)
        assert [u.text for u in emitted] == ["is checking Acme's renewal"]

        director.observe(task, Thinking("**Comparing Acme's Q4 contract clauses**"))
        director.observe(
            task, CorrectionTaken(message_id=2, text="Skip Acme and check Globex calendar instead")
        )
        for _ in range(5):
            await asyncio.sleep(0)

        assert len(transport.requests) == 2
        refresh_input = transport.requests[1].history[0].content
        assert "Skip Acme and check Globex calendar instead" in refresh_input
        assert "Comparing Acme's Q4 contract clauses" not in refresh_input

        director.observe(task, ToolStart("c1", "ListCalendarEvents", {}))
        assert emitted[-1].text == "is checking your calendar"

        director.finish(task)
        await one_offs.aclose()


@dataclass(frozen=True)
class _StubCall:
    doing: str = ""


@dataclass(frozen=True)
class _StubChild:
    description: str = ""
    latest_doing: str = ""


@dataclass
class _StubState:
    prompt: str
    phase: str = "parent_running"
    parent_calls: dict[str, _StubCall] = field(default_factory=dict[str, _StubCall])
    children: dict[str, _StubChild] = field(default_factory=dict[str, _StubChild])
    follow_ups: list[str] = field(default_factory=list[str])
    recent_completed: list[str] = field(default_factory=list[str])
    latest_thought: str = ""
    published: StatusUpdate = field(default_factory=lambda: StatusUpdate(None, False))


def test_status_input_and_prompt_distinguish_checking_writing_and_finalizing_phases() -> None:
    prompt_lower = STATUS_LINE_PROMPT.lower()
    assert "checking" in prompt_lower and "researching" in prompt_lower
    assert "writing" in prompt_lower and "creating" in prompt_lower
    assert "finalizing" in prompt_lower
    assert "follow-up" in prompt_lower

    checking = build_status_input(
        _StubState(
            prompt="Audit Acme contract",
            parent_calls={"c1": _StubCall("Checking your calendar")},
        )
    )
    writing = build_status_input(
        _StubState(
            prompt="Draft Globex proposal",
            parent_calls={"c1": _StubCall("Writing a document")},
        )
    )
    finalizing = build_status_input(
        _StubState(
            prompt="Audit Acme contract",
            recent_completed=["Checked your calendar"],
        )
    )
    background = build_status_input(
        _StubState(
            prompt="Compare vendors",
            phase="waiting_children",
            children={"sub-1": _StubChild(description="Check Globex pricing")},
        )
    )

    assert "Phase: checking and researching" in checking
    assert "Phase: writing and creating" in writing
    assert "Phase: finalizing reply" in finalizing
    assert "Phase: running background work" in background
