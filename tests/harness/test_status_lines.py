"""Prompt-aware status lines: boundary parsing, quiet-window pacing, precedence, cloud-computer
immediacy, throttling, cancellations, and live background-subagent tracking."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas.harness.events import (
    CorrectionTaken,
    Thinking,
    ToolComplete,
    ToolStart,
)
from atlas.harness.model_errors import ModelError, ModelNotSetUp
from atlas.harness.openai_stream_events import ModelReply
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.status_lines import (
    MAX_SIDE_CALLS_PER_TURN,
    MIN_SIDE_CALL_INTERVAL_SECONDS,
    QUIET_WINDOW_SECONDS,
    STATUS_LINE_PROMPT,
    STATUS_LINE_SCHEMA,
    StatusLineDirector,
    StatusUpdate,
    parse_status_line,
    synthesize_children_fallback,
)
from atlas.one_off_tasks import OneOffTasks
from atlas.store import sessions, tasks, waits
from atlas.store.db import connect
from atlas.store.usage import Usage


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

    def advance(self, seconds: float) -> None:
        target = self._clock().timestamp() + seconds
        while True:
            due = [
                timer for timer in self._timers if not timer.cancelled and timer.fire_at <= target
            ]
            if not due:
                break
            due.sort(key=lambda timer: timer.fire_at)
            nxt = due[0]
            self._timers.remove(nxt)
            delta = nxt.fire_at - self._clock().timestamp()
            if delta > 0:
                self._clock.advance(delta)
            nxt.callback()
        remaining = target - self._clock().timestamp()
        if remaining > 0:
            self._clock.advance(remaining)

    @property
    def pending(self) -> int:
        return sum(1 for timer in self._timers if not timer.cancelled)


@dataclass
class _FakeTransport:
    replies: list[str | Exception | Callable[[ModelRequest], Any]] = field(
        default_factory=list[str | Exception | Callable[[ModelRequest], Any]]
    )
    requests: list[ModelRequest] = field(default_factory=list[ModelRequest])

    async def reply(self, request: ModelRequest) -> ModelReply:
        self.requests.append(request)
        if not self.replies:
            raise ModelError("unscripted side call", retryable=False)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            result = item(request)
            if asyncio.iscoroutine(result):
                result = await result
            if isinstance(result, Exception):
                raise result
            text = str(result)
        else:
            text = item
        return ModelReply(
            text=text,
            usage=Usage(input_tokens=40, output_tokens=10),
            model="gpt-5-mini",
            call_id=None,
        )


def _begin(
    database: sqlite3.Connection,
    *,
    session_id: str = "chat-1",
    instruction: str = "Check Acme's renewal date",
    trigger: str = "chat",
    parent_id: str | None = None,
    description: str = "",
    subagent_type: str | None = None,
    now: float = 10.0,
) -> tasks.Task:
    if sessions.find_session(database, session_id) is None:
        sessions.create_session(database, session_id, source="chat", model="gpt-5", now=now)
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", instruction), now=now
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=instruction,
        trigger=trigger,
        toolset="chat",
        owner="engine-1",
        now=now,
        parent_id=parent_id,
        description=description,
        subagent_type=subagent_type,
    )


async def _drain() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


# --- Boundary parsing & deterministic child synthesis ---


def test_parse_status_line_accepts_and_normalizes_valid_outputs() -> None:
    assert parse_status_line('{"status": "is checking Acme\'s renewal thread"}') == (
        "is checking Acme's renewal thread"
    )
    assert parse_status_line('```json\n{"status": "Checking Acme\'s renewal."}\n```') == (
        "is checking Acme's renewal"
    )
    assert parse_status_line('{"status": "Atlas is reviewing Q3 invoices..."}') == (
        "is reviewing Q3 invoices"
    )
    assert parse_status_line('{"status": "  Is   drafting the memo!  "}') == (
        "is drafting the memo"
    )


def test_parse_status_line_rejects_generic_filler_tools_long_and_malformed() -> None:
    assert parse_status_line("") is None
    assert parse_status_line('{"status": ""}') is None
    assert parse_status_line('{"status": "is"}') is None
    assert parse_status_line('{"status": "is working on it"}') is None
    assert parse_status_line('{"status": "is getting it done"}') is None
    assert parse_status_line('{"status": "is running background tasks"}') is None
    assert parse_status_line('{"status": "is thinking"}') is None
    assert parse_status_line('{"status": "is thinking it through"}') is None
    assert parse_status_line('{"status": "is running WebSearch for Acme"}') is None
    assert parse_status_line('{"status": "is asking a subagent about Acme"}') is None
    assert parse_status_line('{"status": "is reading the LLM wiki"}') is None
    assert parse_status_line('{"status": "is checking the notepad"}') is None
    assert parse_status_line('{"status": "is " + "x" * 70}') is None
    assert parse_status_line(json.dumps({"status": "is " + "a" * 65})) is None
    assert (
        parse_status_line('{"status": "is one two three four five six seven eight nine ten"}')
        is None
    )
    assert parse_status_line('{"status": "Hello there"}') is None


def test_synthesize_children_fallback_prefers_live_step_then_description_then_subagents() -> None:
    with closing(connect()) as db:
        root = _begin(db, session_id="s1", instruction="Research Acme and Globex")
        c1 = _begin(
            db,
            session_id="c1",
            trigger="job",
            parent_id=root.id,
            description="Check Acme pricing",
        )
        c2 = _begin(
            db,
            session_id="c2",
            trigger="job",
            parent_id=root.id,
            description="Reviewing Globex deck",
        )

        assert (
            synthesize_children_fallback([c1, c2], {c1.id: "Checking your calendar"})
            == "is checking your calendar"
        )
        assert synthesize_children_fallback([c2], {}) == "is reviewing Globex deck"
        assert synthesize_children_fallback([c1], {}) == "is working on Check Acme pricing"
        c_tool = _begin(
            db,
            session_id="c3",
            trigger="job",
            parent_id=root.id,
            description="Run WebSearch",
        )
        assert synthesize_children_fallback([c_tool], {}) == "is coordinating background work"
        assert synthesize_children_fallback([], {}) == "is coordinating background work"


# --- Quiet windows anchored to turn start ---


@pytest.mark.anyio
async def test_quiet_windows_anchor_thinking_and_generic_to_turn_start() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport()
        one_offs = OneOffTasks()
        emitted: list[tuple[str, StatusUpdate]] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda sid, update: emitted.append((sid, update)),
            one_offs=one_offs,
            schedule=scheduler,
        )
        task = _begin(
            db, session_id="s1", instruction="Check Acme's renewal", now=clock().timestamp()
        )

        director.start(task)
        await _drain()
        assert emitted == []

        scheduler.advance(2.4)
        assert emitted == []
        scheduler.advance(0.2)
        assert len(emitted) == 1
        assert emitted[0][1].text == "is thinking it through"
        assert emitted[0][1].on_cloud_computer is False

        director.observe(task, ToolStart("c1", "TodoWrite", {"todos": []}))
        await _drain()
        assert len(emitted) == 1

        scheduler.advance(2.3)
        assert len(emitted) == 1
        scheduler.advance(0.2)
        assert len(emitted) == 2
        assert emitted[1][1].text == "is working on it"

        director.observe(task, ToolStart("c2", "ListCalendarEvents", {}))
        assert len(emitted) == 3
        assert emitted[2][1].text == "is checking your calendar"

        director.finish(task)
        assert emitted[-1][1] == StatusUpdate(None, False)
        assert scheduler.pending == 0
        await one_offs.aclose()


@pytest.mark.anyio
async def test_generic_tool_during_thinking_window_suppresses_thinking_until_five_seconds() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport()
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, update: emitted.append(update),
            one_offs=one_offs,
            schedule=scheduler,
        )
        task = _begin(db, session_id="s1", instruction="Plan my day", now=clock().timestamp())

        director.start(task)
        await _drain()
        scheduler.advance(1.0)
        director.observe(task, ToolStart("c1", "TodoWrite", {"todos": []}))
        scheduler.advance(3.9)
        assert emitted == []
        scheduler.advance(0.2)
        assert [u.text for u in emitted] == ["is working on it"]

        director.finish(task)
        await one_offs.aclose()


# --- Precedence, authored lines, throttling, cap, timeout/error ---


@pytest.mark.anyio
async def test_authored_line_wins_immediately_and_is_never_downgraded_by_fallbacks() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport(
            replies=[
                json.dumps({"status": "is checking Acme's renewal"}),
                json.dumps({"status": "is checking your calendar for Acme"}),
            ]
        )
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, update: emitted.append(update),
            one_offs=one_offs,
            schedule=scheduler,
        )
        task = _begin(
            db, session_id="s1", instruction="When does Acme renew?", now=clock().timestamp()
        )

        director.start(task)
        await _drain()
        assert [u.text for u in emitted] == ["is checking Acme's renewal"]
        assert transport.requests[0].instructions == STATUS_LINE_PROMPT
        assert transport.requests[0].output == STATUS_LINE_SCHEMA
        assert transport.requests[0].cache_scope == "status_line"
        assert transport.requests[0].runs_own is False

        scheduler.advance(1.0)
        director.observe(task, ToolStart("c1", "ListCalendarEvents", {}))
        await _drain()
        assert [u.text for u in emitted] == ["is checking Acme's renewal"]
        assert len(transport.requests) == 1

        scheduler.advance(MIN_SIDE_CALL_INTERVAL_SECONDS - 1.0 + 0.1)
        await _drain()
        assert len(transport.requests) == 2
        assert [u.text for u in emitted] == [
            "is checking Acme's renewal",
            "is checking your calendar for Acme",
        ]

        usage_rows = db.execute("SELECT task FROM usage WHERE session_id='s1'").fetchall()
        assert usage_rows == [("status_line",), ("status_line",)]

        director.finish(task)
        assert emitted[-1] == StatusUpdate(None, False)
        await one_offs.aclose()


@pytest.mark.anyio
async def test_side_calls_are_capped_and_errors_fall_back_silently() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport(
            replies=[
                ModelNotSetUp("no key", cause="missing_key"),
                TimeoutError(),
                *[json.dumps({"status": f"is checking item {i}"}) for i in range(20)],
            ]
        )
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, update: emitted.append(update),
            one_offs=one_offs,
            schedule=scheduler,
        )
        task = _begin(db, session_id="s1", instruction="Audit all items", now=clock().timestamp())

        director.start(task)
        await _drain()
        for i in range(MAX_SIDE_CALLS_PER_TURN + 5):
            scheduler.advance(MIN_SIDE_CALL_INTERVAL_SECONDS + 0.1)
            director.observe(task, ToolStart(f"c{i}", "ListCalendarEvents", {}))
            await _drain()

        assert len(transport.requests) == MAX_SIDE_CALLS_PER_TURN
        assert emitted[0].text == "is thinking it through"
        director.finish(task)
        await one_offs.aclose()


# --- Cloud-computer immediacy ---


@pytest.mark.anyio
async def test_on_cloud_computer_is_never_delayed_and_clears_immediately() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport()
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, update: emitted.append(update),
            one_offs=one_offs,
            schedule=scheduler,
        )
        task = _begin(db, session_id="s1", instruction="Open pricing", now=clock().timestamp())

        director.start(task)
        await _drain()
        assert emitted == []

        director.observe(task, ToolStart("c1", "OpenUrl", {"url": "https://acme.test"}))
        assert emitted == [StatusUpdate("is on its cloud computer", True)]

        director.observe(task, ToolComplete("c1", "OpenUrl", True, "Opened"))
        assert emitted[-1] == StatusUpdate("is on its cloud computer", False)

        director.finish(task)
        assert emitted[-1] == StatusUpdate(None, False)
        await one_offs.aclose()


# --- CorrectionTaken, yielded, waiting_children, multi-child, helpers_held, cold snapshot ---


@pytest.mark.anyio
async def test_correction_cancels_stale_call_and_triggers_urgent_prompt_refresh() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        first_started = asyncio.Event()
        release_first = asyncio.Event()

        async def slow_first(_req: ModelRequest) -> str:
            first_started.set()
            await release_first.wait()
            return json.dumps({"status": "is stale pre-correction line"})

        transport = _FakeTransport(
            replies=[
                slow_first,
                json.dumps({"status": "is checking Globex instead"}),
            ]
        )
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, update: emitted.append(update),
            one_offs=one_offs,
            schedule=scheduler,
        )
        task = _begin(db, session_id="s1", instruction="Check Acme", now=clock().timestamp())

        director.start(task)
        await first_started.wait()

        director.observe(task, CorrectionTaken(message_id=2, text="Actually check Globex"))
        release_first.set()
        await _drain()

        assert [u.text for u in emitted] == ["is checking Globex instead"]
        assert "Actually check Globex" in transport.requests[1].history[0].content
        director.finish(task)
        await one_offs.aclose()


@pytest.mark.anyio
async def test_yielded_keeps_line_alive_and_waiting_children_tracks_background_helpers() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport(
            replies=[
                json.dumps({"status": "is checking Acme's renewal"}),
                json.dumps({"status": "is digging into Acme's pricing in parallel"}),
                json.dumps({"status": "is checking Globex's contract"}),
            ]
        )
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, update: emitted.append(update),
            one_offs=one_offs,
            schedule=scheduler,
        )
        root = _begin(
            db, session_id="s1", instruction="Compare Acme and Globex", now=clock().timestamp()
        )

        director.start(root)
        await _drain()
        assert emitted == [StatusUpdate("is checking Acme's renewal", False)]

        # Yielded quantum keeps line alive without clearing.
        director.finish(root, yielded=True)
        assert emitted == [StatusUpdate("is checking Acme's renewal", False)]

        # Spawn two background children and transition root to waiting/children.
        child_a = _begin(
            db,
            session_id="child-a",
            trigger="job",
            parent_id=root.id,
            description="Check Acme pricing",
            now=clock().timestamp(),
        )
        child_b = _begin(
            db,
            session_id="child-b",
            trigger="job",
            parent_id=root.id,
            description="Check Globex contract",
            now=clock().timestamp(),
        )
        db.execute(
            "UPDATE tasks SET status='waiting', wait_reason=? WHERE id=?",
            (waits.CHILDREN, root.id),
        )
        director.finish(root)
        await _drain()
        assert emitted[-1] == StatusUpdate("is digging into Acme's pricing in parallel", False)
        assert director.snapshot("s1") == StatusUpdate(
            "is digging into Acme's pricing in parallel", False
        )

        # Child A uses cloud computer -> propagates at 0 ms!
        director.start(child_a)
        director.observe(child_a, ToolStart("cc1", "OpenUrl", {"url": "https://acme.test"}))
        assert emitted[-1] == StatusUpdate("is digging into Acme's pricing in parallel", True)
        director.observe(child_a, ToolComplete("cc1", "OpenUrl", True, "done"))
        assert emitted[-1] == StatusUpdate("is digging into Acme's pricing in parallel", False)

        # Child A finishes; child B remains active -> throttled side call updates line.
        db.execute("UPDATE tasks SET status='completed' WHERE id=?", (child_a.id,))
        scheduler.advance(MIN_SIDE_CALL_INTERVAL_SECONDS + 0.1)
        director.finish(child_a)
        await _drain()
        assert emitted[-1] == StatusUpdate("is checking Globex's contract", False)

        # If remaining child B pauses on user (helpers_held), status line clears.
        db.execute(
            "UPDATE tasks SET status='waiting', wait_reason='answer' WHERE id=?",
            (child_b.id,),
        )
        director.finish(child_b)
        assert emitted[-1] == StatusUpdate(None, False)
        assert director.snapshot("s1") is None
        await one_offs.aclose()


@pytest.mark.anyio
async def test_cold_snapshot_synthesizes_fallback_from_db_after_restart() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport()
        one_offs = OneOffTasks()
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, _u: None,
            one_offs=one_offs,
            schedule=scheduler,
        )
        root = _begin(db, session_id="s1", instruction="Audit vendors", now=clock().timestamp())
        child = _begin(
            db,
            session_id="c1",
            trigger="job",
            parent_id=root.id,
            description="Reviewing vendor contracts",
            now=clock().timestamp(),
        )
        db.execute(
            "UPDATE tasks SET status='waiting', wait_reason=? WHERE id=?",
            (waits.CHILDREN, root.id),
        )
        db.execute(
            "INSERT INTO task_steps (task_id, call_id, name, arguments, status, output) "
            "VALUES (?, 'step1', 'OpenUrl', '{\"url\": \"https://acme.test\"}', 'started', '')",
            (child.id,),
        )

        snap = director.snapshot("s1")
        assert snap is not None
        assert snap.text is not None and snap.text.startswith("is ")
        assert snap.on_cloud_computer is True

        # When child is held on user (helpers_held), cold snapshot returns None.
        db.execute(
            "UPDATE tasks SET status='waiting', wait_reason='answer' WHERE id=?", (child.id,)
        )
        assert director.snapshot("s1") is None
        await one_offs.aclose()


@pytest.mark.anyio
async def test_compose_uses_quiet_windows_without_side_calls() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport()
        one_offs = OneOffTasks()
        emitted: list[tuple[str, StatusUpdate]] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda sid, u: emitted.append((sid, u)),
            one_offs=one_offs,
            schedule=scheduler,
        )
        compose = _begin(db, session_id="comp1", trigger="compose", now=clock().timestamp())
        routine = _begin(db, session_id="rout1", trigger="job", now=clock().timestamp())

        director.start(routine)
        director.observe(routine, ToolStart("r1", "ListCalendarEvents", {}))
        director.finish(routine)
        assert emitted == []

        director.start(compose)
        await _drain()
        assert transport.requests == []
        scheduler.advance(QUIET_WINDOW_SECONDS["thinking"] + 0.1)
        assert emitted == [("comp1", StatusUpdate("is thinking it through", False))]
        director.observe(compose, ToolStart("c1", "ListCalendarEvents", {}))
        assert emitted[-1] == ("comp1", StatusUpdate("is checking your calendar", False))
        director.finish(compose)
        assert emitted[-1] == ("comp1", StatusUpdate(None, False))
        assert transport.requests == []
        await one_offs.aclose()


@pytest.mark.anyio
async def test_build_status_input_respects_budget_and_includes_prompt_and_thought() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport(
            replies=[
                json.dumps({"status": "is checking Acme"}),
                json.dumps({"status": "is checking Acme's renewal"}),
            ]
        )
        one_offs = OneOffTasks()
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, _u: None,
            one_offs=one_offs,
            schedule=scheduler,
        )
        task = _begin(
            db,
            session_id="s1",
            instruction="Check Acme " + ("details " * 300),
            trigger="chat",
            now=clock().timestamp(),
        )
        director.start(task)
        await _drain()
        director.observe(task, Thinking("**Looking at Acme's renewal**"))
        scheduler.advance(MIN_SIDE_CALL_INTERVAL_SECONDS + 0.1)
        director.observe(task, ToolStart("c1", "ListCalendarEvents", {}))
        await _drain()
        built = transport.requests[-1].history[0].content
        assert "Check Acme" in built
        assert "Looking at Acme's renewal" in built
        assert len(built) <= 1_200
        director.finish(task)
        await one_offs.aclose()


@pytest.mark.anyio
async def test_dirty_flag_triggers_trailing_edge_call_after_inflight_finishes() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        first_started = asyncio.Event()
        release_first = asyncio.Event()

        async def slow_first(_req: ModelRequest) -> str:
            first_started.set()
            await release_first.wait()
            return json.dumps({"status": "is looking into Acme"})

        transport = _FakeTransport(
            replies=[
                slow_first,
                json.dumps({"status": "is checking your calendar for Acme"}),
            ]
        )
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, u: emitted.append(u),
            one_offs=one_offs,
            schedule=scheduler,
        )
        task = _begin(db, session_id="s1", instruction="Check Acme", now=clock().timestamp())

        director.start(task)
        await first_started.wait()
        director.observe(task, ToolStart("c1", "ListCalendarEvents", {}))
        release_first.set()
        await _drain()
        assert len(transport.requests) == 1
        assert emitted[-1].text == "is looking into Acme"

        scheduler.advance(MIN_SIDE_CALL_INTERVAL_SECONDS + 0.1)
        await _drain()
        assert len(transport.requests) == 2
        assert emitted[-1].text == "is checking your calendar for Acme"
        director.finish(task)
        await one_offs.aclose()


@pytest.mark.anyio
async def test_abort_clear_close_speaking_noop_and_wake_from_waiting_children() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport(
            replies=[
                json.dumps({"status": "is checking Acme's renewal"}),
                json.dumps({"status": "is tracking Acme research"}),
                json.dumps({"status": "is wrapping up Acme's renewal"}),
            ]
        )
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            effort="none",
            clock=clock,
            on_status=lambda _sid, u: emitted.append(u),
            one_offs=one_offs,
            schedule=scheduler,
        )
        root = _begin(db, session_id="s1", instruction="Check Acme", now=clock().timestamp())
        director.start(root)
        await _drain()

        # Speaking tools (SendToUser, ReactToMessage) do not trigger side calls or alter status.
        before_calls = len(transport.requests)
        director.observe(root, ToolStart("s1", "SendToUser", {"content": "Checking now."}))
        director.observe(root, ToolComplete("s1", "SendToUser", True, "Sent"))
        assert len(transport.requests) == before_calls

        # Enter waiting_children, then parent wakes up smoothly without clearing.
        child = _begin(
            db, session_id="c1", trigger="job", parent_id=root.id, description="Research Acme"
        )
        db.execute(
            "UPDATE tasks SET status='waiting', wait_reason=? WHERE id=?",
            (waits.CHILDREN, root.id),
        )
        director.finish(root)
        await _drain()
        assert emitted[-1].text == "is tracking Acme research"

        db.execute("UPDATE tasks SET status='completed' WHERE id=?", (child.id,))
        db.execute("UPDATE tasks SET status='running', wait_reason=NULL WHERE id=?", (root.id,))
        director.start(root)
        await _drain()
        assert None not in [u.text for u in emitted]
        assert emitted[-1].text == "is wrapping up Acme's renewal"

        # Abort clears status line; repeated clear is idempotent.
        director.abort(root)
        assert emitted[-1] == StatusUpdate(None, False)
        count = len(emitted)
        director.clear("s1")
        assert len(emitted) == count

        # Close cancels pending timers cleanly without emitting.
        root2 = _begin(db, session_id="s2", instruction="Another", now=clock().timestamp())
        director.start(root2)
        director.close()
        assert scheduler.pending == 0
        await one_offs.aclose()
