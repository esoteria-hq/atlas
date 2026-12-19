"""Ending a turn on `SendToUser(end_turn=True)` cancels pending status-line timers and side calls
unless a background subagent is still unreported."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import AsyncIterator, Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas.harness.events import MessageComplete, RunEvent, ToolComplete, ToolStart
from atlas.harness.model_errors import ModelError
from atlas.harness.openai_stream_events import ModelReply
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.status_lines import (
    QUIET_WINDOW_SECONDS,
    StatusLineDirector,
    StatusLineRuntime,
    StatusUpdate,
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

    async def reply(self, request: ModelRequest) -> ModelReply:
        if not self.replies:
            raise ModelError("unscripted side call", retryable=False)
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            result = item(request)
            if asyncio.iscoroutine(result):
                result = await result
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
    instruction: str = "Say hi",
    trigger: str = "chat",
    parent_id: str | None = None,
    description: str = "",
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
    )


async def _drain() -> None:
    for _ in range(10):
        await asyncio.sleep(0)


@pytest.mark.anyio
async def test_final_send_to_user_cancels_quiet_timer_and_inflight_side_call() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        side_started = asyncio.Event()
        release_side = asyncio.Event()

        async def slow_side(_req: ModelRequest) -> str:
            side_started.set()
            await release_side.wait()
            return json.dumps({"status": "is still thinking about hi"})

        transport = _FakeTransport(replies=[slow_side])
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            StatusLineRuntime(
                effort="none",
                clock=clock,
                on_status=lambda _sid, update: emitted.append(update),
                one_offs=one_offs,
                schedule=scheduler,
            ),
        )
        task = _begin(db, session_id="s1", instruction="Hi", now=clock().timestamp())

        director.start(task)
        await side_started.wait()
        director.observe(
            task, ToolStart("send-1", "SendToUser", {"content": "Hello!", "end_turn": True})
        )
        director.observe(task, ToolComplete("send-1", "SendToUser", True, "Sent", ends_run=True))

        assert scheduler.pending == 0
        scheduler.advance(QUIET_WINDOW_SECONDS["thinking"] + 1.0)
        release_side.set()
        await _drain()

        assert emitted == []
        director.finish(task)
        assert emitted == []
        await one_offs.aclose()


@pytest.mark.anyio
async def test_track_clears_existing_status_strictly_before_message_complete_after_final_send() -> (
    None
):
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        transport = _FakeTransport()
        one_offs = OneOffTasks()
        timeline: list[str] = []
        director = StatusLineDirector(
            db,
            transport,
            StatusLineRuntime(
                effort="none",
                clock=clock,
                on_status=lambda _sid, update: timeline.append(
                    "status_line.cleared"
                    if update.text is None
                    else f"status_line.set:{update.text}"
                ),
                one_offs=one_offs,
                schedule=scheduler,
            ),
        )
        task = _begin(db, session_id="s1", instruction="Check calendar", now=clock().timestamp())

        async def stream() -> AsyncIterator[RunEvent]:
            yield ToolStart("c1", "ListCalendarEvents", {})
            yield ToolComplete("c1", "ListCalendarEvents", True, "Listed")
            yield ToolStart("s1", "SendToUser", {"content": "You are free.", "end_turn": True})
            yield ToolComplete("s1", "SendToUser", True, "Sent", ends_run=True)
            scheduler.advance(QUIET_WINDOW_SECONDS["generic"] + 1.0)
            yield MessageComplete("complete", "You are free.")

        async for event in director.track(task, stream()):
            if isinstance(event, MessageComplete):
                timeline.append("message.complete")

        assert timeline == [
            "status_line.set:is checking your calendar",
            "status_line.cleared",
            "message.complete",
        ]
        await one_offs.aclose()


@pytest.mark.anyio
async def test_final_send_to_user_keeps_status_line_with_unreported_subagent() -> None:
    with closing(connect()) as db:
        clock = _FakeClock()
        scheduler = _FakeScheduler(clock)
        side_started = asyncio.Event()
        release_side = asyncio.Event()

        async def slow_side(_req: ModelRequest) -> str:
            side_started.set()
            await release_side.wait()
            return json.dumps({"status": "is researching Acme in the background"})

        transport = _FakeTransport(replies=[slow_side])
        one_offs = OneOffTasks()
        emitted: list[StatusUpdate] = []
        director = StatusLineDirector(
            db,
            transport,
            StatusLineRuntime(
                effort="none",
                clock=clock,
                on_status=lambda _sid, update: emitted.append(update),
                one_offs=one_offs,
                schedule=scheduler,
            ),
        )
        root = _begin(db, session_id="s1", instruction="Research Acme", now=clock().timestamp())
        director.start(root)
        await side_started.wait()

        _begin(
            db,
            session_id="child-1",
            trigger="job",
            parent_id=root.id,
            description="Research Acme",
            now=clock().timestamp(),
        )
        director.observe(
            root, ToolStart("send-1", "SendToUser", {"content": "On it.", "end_turn": True})
        )
        director.observe(root, ToolComplete("send-1", "SendToUser", True, "Sent", ends_run=True))

        release_side.set()
        await _drain()
        assert [u.text for u in emitted] == ["is researching Acme in the background"]

        db.execute(
            "UPDATE tasks SET status='waiting', wait_reason=? WHERE id=?",
            (waits.CHILDREN, root.id),
        )
        director.finish(root)
        assert StatusUpdate(None, False) not in emitted
        assert director.snapshot("s1") == StatusUpdate(
            "is researching Acme in the background", False
        )
        await one_offs.aclose()
