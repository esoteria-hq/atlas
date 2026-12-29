"""Live chat and Compose status lines: quiet-window pacing, async side-model authoring,
cloud-computer immediacy, and background-subagent status ownership."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from collections import deque
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol

from atlas.browsing_place import where_atlas_browses
from atlas.harness.events import (
    CorrectionTaken,
    MessageComplete,
    RunEvent,
    Thinking,
    ToolComplete,
    ToolStart,
)
from atlas.harness.model_errors import ModelError, ModelNotSetUp
from atlas.harness.openai_stream_events import ModelReply
from atlas.harness.openai_transport import ModelRequest
from atlas.harness.status_line_text import (
    MAX_STATUS_WORDS as MAX_STATUS_WORDS,
)
from atlas.harness.status_line_text import (
    STATUS_ANSWER_TOKENS as STATUS_ANSWER_TOKENS,
)
from atlas.harness.status_line_text import (
    STATUS_INPUT_CHARS as STATUS_INPUT_CHARS,
)
from atlas.harness.status_line_text import (
    STATUS_LINE_PROMPT as STATUS_LINE_PROMPT,
)
from atlas.harness.status_line_text import (
    STATUS_LINE_SCHEMA as STATUS_LINE_SCHEMA,
)
from atlas.harness.status_line_text import (
    build_status_input as build_status_input,
)
from atlas.harness.status_line_text import (
    parse_status_line as parse_status_line,
)
from atlas.harness.status_line_text import (
    status_line_request as status_line_request,
)
from atlas.harness.status_line_text import (
    synthesize_children_fallback as synthesize_children_fallback,
)
from atlas.model_providers import provider
from atlas.model_settings import Effort
from atlas.one_off_tasks import OneOffTasks
from atlas.store import model_keys, subagent_reports, tasks, waits
from atlas.store.lifecycles import TASKS
from atlas.store.tasks import Task
from atlas.store.usage import record_usage
from atlas.tools.registry import (
    STATUS_PHRASES,
    StatusKind,
    StatusPace,
    on_the_cloud_computer,
    pace_of,
    parse_arguments,
    status_kind,
    step_words,
    thought_line,
)

logger = logging.getLogger(__name__)

QUIET_WINDOW_SECONDS: dict[StatusPace, float] = {"immediate": 0.0, "thinking": 2.5, "generic": 5.0}

MIN_SIDE_CALL_INTERVAL_SECONDS = 3.0
SIDE_CALL_TIMEOUT_SECONDS = 4.0
MAX_SIDE_CALLS_PER_TURN = 12
_ROOT_CACHE_MAX = 4096
_OBSERVED_EVENTS = (ToolStart, ToolComplete, CorrectionTaken, Thinking)

type StatusMode = Literal["chat", "compose"]
type LineOrigin = Literal["authored", "specific", "thinking", "generic"]
type SessionPhase = Literal["parent_running", "waiting_children"]


@dataclass(frozen=True)
class StatusUpdate:
    """Emitted whenever a session's visible status line or cloud-computer indicator changes.
    `text is None` clears the line; when `on_cloud_computer` is True, `text` is never None."""

    text: str | None
    on_cloud_computer: bool = False


CLEARED = StatusUpdate(None)

type StatusListener = Callable[[str, StatusUpdate], None]


def no_status_listener(_session_id: str, _update: StatusUpdate) -> None:
    pass


class TimerHandle(Protocol):
    def cancel(self) -> None: ...


class _ReplyTransport(Protocol):
    async def reply(self, request: ModelRequest) -> ModelReply: ...


type Schedule = Callable[[float, Callable[[], None]], TimerHandle]


def _schedule_on_loop(delay: float, callback: Callable[[], None]) -> TimerHandle:
    # real clock: UI status-line quiet-window and side-call throttle pacing
    return asyncio.get_running_loop().call_later(delay, callback)


@dataclass(frozen=True)
class _ActiveCall:
    call_id: str
    kind: StatusKind
    doing: str
    did: str
    on_computer: bool


@dataclass
class _ChildState:
    task_id: str
    description: str
    subagent_type: str | None
    active_calls: dict[str, _ActiveCall] = field(default_factory=dict[str, _ActiveCall])

    @property
    def on_computer(self) -> bool:
        return any(call.on_computer for call in self.active_calls.values())

    @property
    def latest_doing(self) -> str:
        return next(reversed(self.active_calls.values())).doing if self.active_calls else ""


@dataclass
class _SessionState:
    session_id: str
    root_task_id: str
    mode: StatusMode
    phase: SessionPhase
    prompt: str
    started_at: float
    generation: int = 0
    published: StatusUpdate = field(default_factory=lambda: CLEARED)
    published_origin: LineOrigin | None = None
    parent_calls: dict[str, _ActiveCall] = field(default_factory=dict[str, _ActiveCall])
    children: dict[str, _ChildState] = field(default_factory=dict[str, _ChildState])
    follow_ups: deque[str] = field(default_factory=lambda: deque(maxlen=3))
    recent_completed: deque[str] = field(default_factory=lambda: deque(maxlen=4))
    latest_thought: str = ""
    fallback_kind: StatusKind | None = None
    drawn: dict[StatusKind, int] = field(default_factory=dict[StatusKind, int])
    quiet_timer: TimerHandle | None = None
    throttle_timer: TimerHandle | None = None
    inflight_call: asyncio.Task[None] | None = None
    last_side_call_at: float = float("-inf")
    side_calls_this_turn: int = 0
    dirty: bool = False

    @property
    def on_cloud_computer(self) -> bool:
        return any(call.on_computer for call in self.parent_calls.values()) or any(
            child.on_computer for child in self.children.values()
        )


@dataclass(frozen=True)
class StatusLineRuntime:
    """Runtime hooks and settings for `StatusLineDirector`."""

    effort: Effort
    clock: Callable[[], datetime]
    one_offs: OneOffTasks
    on_status: StatusListener = no_status_listener
    schedule: Schedule = _schedule_on_loop
    session_transport: Callable[[str], _ReplyTransport] | None = None


class StatusLineDirector:
    """Single engine owner of chat and Compose status lines, including quiet-window pacing,
    async side-model authoring, cloud-computer immediacy, and background subagent tracking."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        transport: _ReplyTransport,
        runtime: StatusLineRuntime,
    ) -> None:
        self._connection = connection
        self._transport = transport
        self._effort: Effort = runtime.effort
        self._clock = runtime.clock
        self._on_status = runtime.on_status
        self._one_offs = runtime.one_offs
        self._schedule = runtime.schedule
        self._for_session = runtime.session_transport
        self._sessions: dict[str, _SessionState] = {}
        self._root_cache: dict[str, tuple[str, str] | None] = {}

    def _cache_root(self, task_id: str, ref: tuple[str, str] | None) -> None:
        if len(self._root_cache) >= _ROOT_CACHE_MAX and task_id not in self._root_cache:
            self._root_cache.pop(next(iter(self._root_cache)))
        self._root_cache[task_id] = ref

    def _chat_root_ref(self, task: Task) -> tuple[str, str] | None:
        if task.id in self._root_cache:
            return self._root_cache[task.id]
        root = tasks.chat_root(self._connection, task)
        ref = (root.id, root.session_id) if root is not None else None
        self._cache_root(task.id, ref)
        return ref

    def _now(self) -> float:
        return self._clock().timestamp()

    async def observe_stream(
        self, task: Task, events: AsyncIterator[RunEvent]
    ) -> AsyncIterator[RunEvent]:
        """Run inside `_task_events` so `runs.current` and `execution_allowance` bind to side
        calls; starts the session state and observes each non-terminal event after yielding it."""
        self.start(task)
        async for event in events:
            yield event
            if not isinstance(event, MessageComplete):
                self.observe(task, event)

    async def settle_stream(
        self, task: Task, events: AsyncIterator[RunEvent]
    ) -> AsyncIterator[RunEvent]:
        """Run outside `_task_events` so `task_endings.finished` has updated SQLite before
        `finish()` inspects `waiting/children`, clearing strictly before `MessageComplete`."""
        finished = False
        try:
            async for event in events:
                if isinstance(event, MessageComplete):
                    finished = True
                    if event.status == "interrupted":
                        self.abort(task)
                    else:
                        self.finish(task, yielded=(event.status == "yielded"))
                yield event
        finally:
            if not finished:
                self.abort(task)

    def track(self, task: Task, events: AsyncIterator[RunEvent]) -> AsyncIterator[RunEvent]:
        """Observe one task's event stream from start through MessageComplete or abort."""
        return self.settle_stream(task, self.observe_stream(task, events))

    def start(self, task: Task) -> None:
        """Called by `track` when a run begins."""
        if task.parent_id is None:
            if task.trigger in ("chat", "compose"):
                mode: StatusMode = "chat" if task.trigger == "chat" else "compose"
                self._start_root(task, mode=mode)
            return
        root = tasks.chat_root(self._connection, task)
        self._cache_root(task.id, (root.id, root.session_id) if root is not None else None)
        if root is None:
            return
        state = self._sessions.get(root.session_id)
        if state is None:
            if not _can_wait_on_children(self._connection, root):
                return
            state = self._rehydrate_waiting_children(root)
        desc = task.description or task.instruction
        state.children[task.id] = _ChildState(task.id, desc, task.subagent_type)
        if state.phase == "waiting_children" and state.published.text is None:
            self._emit_children_fallback(state, root.id)
        self._request_side_call(state, urgent=False)

    def _start_root(self, task: Task, *, mode: StatusMode) -> None:
        existing = self._sessions.get(task.session_id)
        if (
            existing is not None
            and existing.mode == mode
            and existing.phase == "parent_running"
            and existing.root_task_id == task.id
        ):
            if existing.published.text is None and existing.quiet_timer is None:
                self._arm_quiet_window(existing, "thinking")
            return
        if existing is not None and existing.mode == mode and existing.phase == "waiting_children":
            self._cancel_timers_and_call(existing)
            existing.generation += 1
            existing.root_task_id = task.id
            existing.phase = "parent_running"
            existing.started_at = self._now()
            existing.side_calls_this_turn = 0
            existing.dirty = False
            if task.instruction.strip():
                existing.prompt = task.instruction.strip()
            if existing.published.text is None:
                self._arm_quiet_window(existing, "thinking")
            self._request_side_call(existing, urgent=True)
            return
        if existing is not None:
            self.clear(task.session_id)
        state = _SessionState(
            session_id=task.session_id,
            root_task_id=task.id,
            mode=mode,
            phase="parent_running",
            prompt=task.instruction.strip(),
            started_at=self._now(),
        )
        self._sessions[task.session_id] = state
        self._arm_quiet_window(state, "thinking")
        self._request_side_call(state, urgent=True)

    def _rehydrate_waiting_children(self, root: Task) -> _SessionState:
        state = _SessionState(
            session_id=root.session_id,
            root_task_id=root.id,
            mode="chat",
            phase="waiting_children",
            prompt=root.instruction.strip(),
            started_at=self._now(),
        )
        for child in tasks.active_children(self._connection, root.id):
            desc = child.description or child.instruction
            state.children[child.id] = _ChildState(child.id, desc, child.subagent_type)
        self._sessions[root.session_id] = state
        return state

    def observe(self, task: Task, event: RunEvent) -> None:
        """Called by `track` for each `RunEvent` before it is yielded."""
        if not isinstance(event, _OBSERVED_EVENTS):
            return
        resolved = self._resolve_state(task)
        if resolved is None:
            return
        state, child = resolved
        match event:
            case ToolStart(call_id=call_id, name=name, arguments=arguments):
                self._on_tool_start(state, child, call_id, name, arguments)
            case ToolComplete():
                self._on_tool_complete(state, child, task, event)
            case CorrectionTaken(text=text) if child is None:
                self._on_correction(state, text)
            case Thinking(text=text):
                if thought := thought_line(text):
                    state.latest_thought = thought
            case _:
                pass

    def _resolve_state(self, task: Task) -> tuple[_SessionState, _ChildState | None] | None:
        if task.parent_id is None:
            state = self._sessions.get(task.session_id)
            return (state, None) if state is not None and state.root_task_id == task.id else None
        ref = self._chat_root_ref(task)
        if ref is None or (state := self._sessions.get(ref[1])) is None:
            return None
        desc = task.description or task.instruction
        child = state.children.setdefault(task.id, _ChildState(task.id, desc, task.subagent_type))
        return state, child

    def _on_tool_start(
        self,
        state: _SessionState,
        child: _ChildState | None,
        call_id: str,
        name: str,
        arguments: dict[str, Any],
    ) -> None:
        kind = status_kind(name, arguments) or "working"
        if kind == "on_its_cloud_computer" and where_atlas_browses() == "atlas_chrome":
            kind = "in_its_browser"
        on_cc = on_the_cloud_computer(name, arguments)
        words = step_words(name, arguments)
        call = _ActiveCall(call_id, kind, words.doing, words.did, on_cc)
        (state.parent_calls if child is None else child.active_calls)[call_id] = call
        if kind == "speaking" and not on_cc:
            return
        if on_cc:
            self._on_cloud_tool_start(state, kind)
        elif child is not None:
            self._on_child_tool_start(state)
        else:
            self._on_parent_tool_start(state, kind)
        self._request_side_call(state, urgent=False)

    def _on_cloud_tool_start(self, state: _SessionState, kind: StatusKind) -> None:
        self._cancel_quiet_timer(state)
        if state.published_origin == "authored" and state.published.text is not None:
            self._emit(state, state.published.text, "authored")
            return
        cloud_kind = kind if STATUS_PHRASES[kind] else _cloud_kind()
        state.fallback_kind = cloud_kind
        self._emit(state, self._draw_phrase(state, cloud_kind), "specific")

    def _emit_children_fallback(
        self, state: _SessionState, root_id: str, active: list[Task] | None = None
    ) -> None:
        rows = tasks.active_children(self._connection, root_id) if active is None else active
        self._emit(
            state, synthesize_children_fallback(rows, _child_steps(state.children)), "specific"
        )

    def _on_child_tool_start(self, state: _SessionState) -> None:
        if state.phase == "waiting_children" and state.published.text is None:
            self._emit_children_fallback(state, state.root_task_id)

    def _on_parent_tool_start(self, state: _SessionState, kind: StatusKind) -> None:
        if state.mode == "compose" or pace_of(kind) == "immediate":
            if state.published_origin != "authored":
                self._cancel_quiet_timer(state)
                if kind != state.fallback_kind or state.published.text is None:
                    state.fallback_kind = kind
                    self._emit(state, self._draw_phrase(state, kind), "specific")
        elif state.published_origin not in ("authored", "specific") and not (
            state.published_origin == "generic" and state.fallback_kind == "working"
        ):
            self._arm_quiet_window(state, "working")

    def _on_tool_complete(
        self, state: _SessionState, child: _ChildState | None, task: Task, event: ToolComplete
    ) -> None:
        finished = (state.parent_calls if child is None else child.active_calls).pop(
            event.call_id, None
        )
        if finished is not None and finished.kind != "speaking":
            did = finished.did or step_words(event.name, {}).did
            if did and (not state.recent_completed or state.recent_completed[-1] != did):
                state.recent_completed.append(did)
        self._sync_cloud_flag(state)
        if (
            child is None
            and event.ok
            and event.ends_run
            and not subagent_reports.unreported_subagents(self._connection, task.id)
        ):
            state.generation += 1
            self._cancel_timers_and_call(state)

    def _on_correction(self, state: _SessionState, text: str) -> None:
        if note := text.strip():
            state.follow_ups.append(note[:240])
        state.latest_thought = ""
        state.fallback_kind = state.published_origin = None
        state.generation += 1
        self._cancel_throttle_and_call(state)
        state.dirty = True
        self._request_side_call(state, urgent=True)

    def finish(self, task: Task, *, yielded: bool = False) -> None:
        """Called by `track` on `MessageComplete`, strictly before yielding it."""
        if task.parent_id is None:
            self._finish_root(task, yielded=yielded)
        else:
            self._finish_child(task, yielded=yielded)

    def _finish_root(self, task: Task, *, yielded: bool) -> None:
        state = self._sessions.get(task.session_id)
        if state is None or state.root_task_id != task.id:
            return
        if yielded:
            state.parent_calls.clear()
            self._sync_cloud_flag(state)
            return
        current = tasks.find(self._connection, task.id)
        if (
            current is not None
            and current.status == "waiting"
            and current.wait_reason == waits.CHILDREN
            and not current.stop_requested
            and not current.superseded
        ):
            if _helpers_held(self._connection, current):
                self.clear(task.session_id)
                return
            state.phase = "waiting_children"
            state.parent_calls.clear()
            self._cancel_quiet_timer(state)
            active = tasks.active_children(self._connection, current.id)
            active_ids = {child.id for child in active}
            for child_id in list(state.children):
                if child_id not in active_ids:
                    del state.children[child_id]
            for child in active:
                desc = child.description or child.instruction
                state.children.setdefault(
                    child.id, _ChildState(child.id, desc, child.subagent_type)
                )
            if state.published.text is None:
                self._emit_children_fallback(state, current.id, active)
            else:
                self._sync_cloud_flag(state)
            self._request_side_call(state, urgent=True)
            return
        self.clear(task.session_id)

    def _finish_child(self, task: Task, *, yielded: bool) -> None:
        ref = self._chat_root_ref(task)
        if ref is None or (state := self._sessions.get(ref[1])) is None:
            return
        if yielded:
            if (child := state.children.get(task.id)) is not None:
                child.active_calls.clear()
            self._sync_cloud_flag(state)
            return
        self._record_child_done(state, task.id)
        if state.phase == "waiting_children":
            self._refresh_waiting_root(state, ref[0])

    def _record_child_done(self, state: _SessionState, task_id: str) -> None:
        if (finished := state.children.pop(task_id, None)) is not None and finished.description:
            done_note = f"Finished {finished.description}"
            if not state.recent_completed or state.recent_completed[-1] != done_note:
                state.recent_completed.append(done_note)
        self._sync_cloud_flag(state)

    def _refresh_waiting_root(self, state: _SessionState, root_id: str) -> None:
        fresh_root = tasks.find(self._connection, root_id)
        if fresh_root is None or fresh_root.stop_requested or fresh_root.superseded:
            self.clear(state.session_id)
        elif _can_wait_on_children(self._connection, fresh_root):
            if state.children or tasks.active_children(self._connection, fresh_root.id):
                self._request_side_call(state, urgent=False)
        elif fresh_root.status not in ("ready", "running"):
            self.clear(state.session_id)

    def abort(self, task: Task) -> None:
        """Called by `track` when a run is interrupted, crashes, or ends without completion."""
        if task.parent_id is None:
            state = self._sessions.get(task.session_id)
            if state is not None and state.root_task_id == task.id:
                self.clear(task.session_id)
            return
        ref = self._chat_root_ref(task)
        if ref is None or (state := self._sessions.get(ref[1])) is None:
            return
        state.children.pop(task.id, None)
        self._sync_cloud_flag(state)
        if state.phase == "waiting_children":
            fresh_root = tasks.find(self._connection, ref[0])
            if (
                fresh_root is None
                or fresh_root.stop_requested
                or fresh_root.superseded
                or (
                    fresh_root.status not in ("ready", "running")
                    and not _can_wait_on_children(self._connection, fresh_root)
                )
            ):
                self.clear(ref[1])

    def clear(self, session_id: str) -> None:
        """Idempotently cancels timers and in-flight side calls, drops session state, and emits
        `StatusUpdate(None, False)` so any live client clears even after a cold restart."""
        state = self._sessions.pop(session_id, None)
        if state is None:
            self._on_status(session_id, CLEARED)
            return
        state.generation += 1
        self._cancel_timers_and_call(state)
        if state.published != CLEARED:
            state.published = CLEARED
            state.published_origin = None
            self._on_status(session_id, CLEARED)

    def snapshot(self, session_id: str) -> StatusUpdate | None:
        """Authoritative current status for `session.resume` and `task.list`."""
        if (state := self._sessions.get(session_id)) is not None:
            return state.published if state.published.text is not None else None
        latest = tasks.latest_top_level(self._connection, session_id)
        if latest is None or not _can_wait_on_children(self._connection, latest):
            return None
        active = tasks.active_children(self._connection, latest.id)
        if not active:
            return None
        steps_by_task: dict[str, str] = {}
        on_cc = False
        for child in active:
            for step in reversed(tasks.steps(self._connection, child.id)):
                if step["status"] == "started":
                    args = parse_arguments(step["arguments"]) or {}
                    on_cc = on_cc or on_the_cloud_computer(step["name"], args)
                    steps_by_task[child.id] = step_words(step["name"], args).doing
                    break
        return StatusUpdate(
            text=synthesize_children_fallback(active, steps_by_task), on_cloud_computer=on_cc
        )

    def close(self) -> None:
        """Cancel all timer handles on engine shutdown (`Agent.aclose`)."""
        for state in self._sessions.values():
            state.generation += 1
            self._cancel_timers_and_call(state)
        self._sessions.clear()
        self._root_cache.clear()

    def _sync_cloud_flag(self, state: _SessionState) -> None:
        if state.published.on_cloud_computer and not state.on_cloud_computer:
            self._emit(state, state.published.text, state.published_origin)

    def _emit(self, state: _SessionState, text: str | None, origin: LineOrigin | None) -> None:
        on_cc = state.on_cloud_computer
        effective_text, effective_origin = text, origin
        if on_cc and effective_text is None:
            effective_text = self._draw_phrase(state, _cloud_kind())
            effective_origin = "specific"
        update = StatusUpdate(effective_text, on_cloud_computer=on_cc if effective_text else False)
        if update == state.published:
            return
        state.published = update
        state.published_origin = effective_origin if effective_text is not None else None
        self._on_status(state.session_id, update)

    def _draw_phrase(self, state: _SessionState, kind: StatusKind) -> str:
        phrases = STATUS_PHRASES[kind] or STATUS_PHRASES["working"]
        index = state.drawn.get(kind, 0)
        state.drawn[kind] = index + 1
        return phrases[index % len(phrases)]

    def _arm_quiet_window(self, state: _SessionState, kind: StatusKind) -> None:
        self._cancel_quiet_timer(state)
        remaining = max(0.0, QUIET_WINDOW_SECONDS[pace_of(kind)] - (self._now() - state.started_at))
        origin: LineOrigin = "thinking" if kind == "thinking" else "generic"
        gen = state.generation

        def _fire() -> None:
            state.quiet_timer = None
            if self._sessions.get(state.session_id) is not state or state.generation != gen:
                return
            if kind == "thinking" and state.published.text is not None:
                return
            if kind == "working" and state.published_origin in ("authored", "specific"):
                return
            state.fallback_kind = kind
            self._emit(state, self._draw_phrase(state, kind), origin)

        if remaining <= 0.0:
            _fire()
        else:
            state.quiet_timer = self._schedule(remaining, _fire)

    def _request_side_call(self, state: _SessionState, *, urgent: bool = False) -> None:
        transport = self._for_session(state.session_id) if self._for_session else self._transport
        if (
            state.mode != "chat"
            or state.side_calls_this_turn >= MAX_SIDE_CALLS_PER_TURN
            or _skips_side_calls(self._connection, transport)
        ):
            return
        if state.inflight_call is not None and not state.inflight_call.done():
            state.dirty = True
            return
        elapsed = self._now() - state.last_side_call_at
        wait = 0.0 if urgent else max(0.0, MIN_SIDE_CALL_INTERVAL_SECONDS - elapsed)
        if wait > 0.0:
            state.dirty = True
            if state.throttle_timer is None:
                gen = state.generation
                state.throttle_timer = self._schedule(wait, lambda: self._flush_dirty(state, gen))
            return
        if state.throttle_timer is not None:
            state.throttle_timer.cancel()
            state.throttle_timer = None
        state.dirty = False
        state.last_side_call_at = self._now()
        state.side_calls_this_turn += 1
        gen = state.generation
        prompt_text = build_status_input(state)
        state.inflight_call = self._one_offs.spawn(
            "status_line", self._run_side_call(state, gen, prompt_text, transport)
        )

    def _flush_dirty(self, state: _SessionState, gen: int) -> None:
        state.throttle_timer = None
        if (
            self._sessions.get(state.session_id) is state
            and state.generation == gen
            and state.dirty
        ):
            self._request_side_call(state, urgent=False)

    async def _run_side_call(
        self, state: _SessionState, gen: int, prompt_text: str, transport: _ReplyTransport
    ) -> None:
        cancelled = False
        try:
            try:
                async with asyncio.timeout(SIDE_CALL_TIMEOUT_SECONDS):
                    req = status_line_request(prompt_text, self._effort)
                    reply = await transport.reply(req)
            except (TimeoutError, ModelError, ModelNotSetUp):
                return
            except Exception:
                logger.debug("status_line side call failed", exc_info=True)
                return
            record_usage(
                self._connection,
                state.session_id,
                task="status_line",
                model=reply.model,
                usage=reply.usage,
                call_id=reply.call_id,
                now=self._now(),
            )
            line = parse_status_line(reply.text)
            if (
                line is not None
                and self._sessions.get(state.session_id) is state
                and state.generation == gen
            ):
                self._cancel_quiet_timer(state)
                self._emit(state, line, "authored")
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            if state.inflight_call is asyncio.current_task():
                state.inflight_call = None
            if (
                not cancelled
                and state.dirty
                and self._sessions.get(state.session_id) is state
                and state.generation == gen
            ):
                self._request_side_call(state, urgent=False)

    def _cancel_quiet_timer(self, state: _SessionState) -> None:
        if state.quiet_timer is not None:
            state.quiet_timer.cancel()
            state.quiet_timer = None

    def _cancel_throttle_and_call(self, state: _SessionState) -> None:
        if state.throttle_timer is not None:
            state.throttle_timer.cancel()
            state.throttle_timer = None
        if state.inflight_call is not None and not state.inflight_call.done():
            state.inflight_call.cancel()
        state.inflight_call = None
        state.dirty = False

    def _cancel_timers_and_call(self, state: _SessionState) -> None:
        self._cancel_quiet_timer(state)
        self._cancel_throttle_and_call(state)


def _skips_side_calls(database: sqlite3.Connection, transport: _ReplyTransport) -> bool:
    """Skip status-line side calls on a user's own key whose provider enforces tight busy/daily
    request limits (such as Google's free Gemini tier)."""
    atlas_key = getattr(transport, "atlas_key", True)
    own, plan = model_keys.saved(database), model_keys.plan(database)
    if model_keys.use(plan, own, atlas_key=atlas_key) != "own-key" or own is None:
        return False
    chosen = provider(own.provider)
    return chosen is not None and chosen.busy_tries is not None


def _cloud_kind() -> StatusKind:
    return "in_its_browser" if where_atlas_browses() == "atlas_chrome" else "on_its_cloud_computer"


def _child_steps(children: dict[str, _ChildState]) -> dict[str, str]:
    return {cid: child.latest_doing for cid, child in children.items() if child.latest_doing}


def _can_wait_on_children(database: sqlite3.Connection, task: Task) -> bool:
    return (
        task.status == "waiting"
        and task.wait_reason == waits.CHILDREN
        and not task.stop_requested
        and not task.superseded
        and not _helpers_held(database, task)
    )


def _helpers_held(database: sqlite3.Connection, task: Task) -> bool:
    if task.status != "waiting" or task.wait_reason != waits.CHILDREN:
        return False
    going = [
        (each.status, each.wait_reason)
        for each in tasks.with_subagents(database, task.id)
        if each.id != task.id and each.status in TASKS.group("unfinished") and not each.superseded
    ]
    if not going:
        return True
    waiting_on_them = ("waiting", waits.CHILDREN)

    def _paused(status: str, wait: str | None) -> bool:
        return status == "waiting" and wait in waits.SET_ASIDE

    return any(_paused(*each) for each in going) and all(
        _paused(*each) or each == waiting_on_them for each in going
    )
