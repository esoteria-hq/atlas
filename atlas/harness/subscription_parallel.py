"""Parallel tool-batch orchestration shared by Codex and Claude subscription turns."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing, suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from atlas.harness import after_step, conversation_notes, stopped_calls, warm_chat_sessions
from atlas.harness.after_step import hands_over
from atlas.harness.call_so_far import SoFar
from atlas.harness.codex_app_server import Connection
from atlas.harness.events import MessageComplete, RunEvent, ToolComplete
from atlas.harness.subscription_turn_common import (
    SubscriptionCodeState,
    after_subscription_code_step,
    pre_step_abort,
)
from atlas.harness.tool_batches import MAX_CONCURRENCY, batches, parallel_slot, together
from atlas.harness.tool_call import tool_start
from atlas.harness.tool_step import run_tool as default_run_tool
from atlas.harness.warm_chat_sessions import waits_for_user
from atlas.store import tasks
from atlas.store.sessions import JsonObject, ToolCall
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

# Codex streams parallel `item/tool/call` requests as each call's JSON arguments finish
# generating, so consecutive calls in one model response can arrive tens of milliseconds apart
# before `turn/moderationMetadata` closes the burst.
_CODEX_BURST_IDLE = 0.06
_CODEX_BURST_MAX = 0.5
_TURN_ENDED = "Not run: the turn already ended."


async def collect_codex_burst(
    connection: Connection,
    first: tuple[object, JsonObject],
    *,
    matches_turn: Callable[[JsonObject], bool],
) -> list[tuple[object, JsonObject]]:
    """Coalesce consecutive `item/tool/call` requests from the same Codex model response,
    putting any non-tool notification back on `connection` without losing order."""
    burst: list[tuple[object, JsonObject]] = [first]
    loop = asyncio.get_running_loop()
    deadline = loop.time() + _CODEX_BURST_MAX  # real clock: a timeout
    while (remaining := deadline - loop.time()) > 0:  # real clock: a timeout
        got, message = await connection.next_within(min(_CODEX_BURST_IDLE, remaining))
        if not got:
            break
        if message is None:
            connection.push_back(None)
            break
        match message:
            case {"method": "item/tool/call", "id": asked, "params": {**params}}:
                burst.append((asked, cast(JsonObject, params)))
            case {
                "method": "item/started",
                "params": {"item": {"type": "dynamicToolCall"}},
            } if matches_turn(message):
                continue
            case _:
                connection.push_back(message)
                break
    return burst


@dataclass(frozen=True)
class CodexBatchContext:
    """Turn-scoped callbacks and reply state for executing one Codex tool burst."""

    offered: frozenset[str]
    before: str
    to_type: bool | None
    so_far: Callable[[], SoFar]
    total: Callable[[], Usage]
    run_tool: Callable[[RunContext, ToolCall, frozenset[str]], AsyncGenerator[RunEvent]] = (
        default_run_tool
    )
    code_state: SubscriptionCodeState | None = None


@dataclass
class CodexBatchOutcome:
    """State transitions produced while executing one coalesced Codex tool burst."""

    ended: bool = False
    redirected: bool = False
    handed_over: bool = False
    settling_warm: bool = False
    started_task: bool = False


async def run_codex_batches(
    run: RunContext,
    calls: Sequence[ToolCall],
    context: CodexBatchContext,
    outcome: CodexBatchOutcome,
) -> AsyncGenerator[RunEvent]:
    """Run `calls` through `tool_batches.batches` / `together`, preserving barriers and recording
    `not_run` outcomes for any trailing calls skipped by stop, redirect, park, or `ends_run`."""
    run.guard.begin_turn()
    index = 0
    for batch in batches(calls):
        rest = calls[index:]
        pre_events = _before_codex_subbatch(run, rest, index, context, outcome)
        if pre_events is not None:
            for event in pre_events:
                yield event
            return
        index += len(batch)
        done_by_id: dict[str, ToolComplete] = {}
        async for event in _execute_codex_subbatch(run, batch, context):
            yield event
            if isinstance(event, ToolComplete):
                done_by_id[event.call_id] = event
        if context.code_state is not None:
            for call in batch:
                await after_subscription_code_step(run, call, context.code_state)
        ran = [(call, done_by_id.get(call.call_id)) for call in batch]
        for event in _after_codex_subbatch(run, ran, calls[index:], context, outcome):
            yield event
        if outcome.ended:
            return
        outcome.started_task = outcome.started_task or any(
            done is not None and done.ok and done.name == "Task" for _, done in ran
        )
    run.delegate_note = ""
    after_step.nudge(run, [call.name for call in calls], started=outcome.started_task)
    conversation_notes.write(run, grace=False)
    run.delegate_note = ""


def _before_codex_subbatch(
    run: RunContext,
    rest: Sequence[ToolCall],
    index: int,
    context: CodexBatchContext,
    outcome: CodexBatchOutcome,
) -> list[RunEvent] | None:
    if aborted := pre_step_abort(run, rest, context.so_far(), context.total(), skipped=index > 0):
        outcome.ended = True
        return aborted
    if index > 0 and run.control.has_corrections:
        outcome.redirected = outcome.ended = True
        return stopped_calls.not_run(
            run,
            rest,
            stopped_calls.CANCELLED_FOR_CORRECTION,
            summary=stopped_calls.NOT_RUN_CORRECTED,
        )
    return None


async def _execute_codex_subbatch(
    run: RunContext, batch: Sequence[ToolCall], context: CodexBatchContext
) -> AsyncGenerator[RunEvent]:
    for call in batch:
        yield tool_start(call, at=run.now())
    if len(batch) > 1:
        async for event in together(
            [context.run_tool(run, call, context.offered) for call in batch]
        ):
            yield event
        return
    async for event in context.run_tool(run, batch[0], context.offered):
        yield event


def _skip_remaining(
    run: RunContext, remaining: Sequence[ToolCall], reason: str, summary: str | None = None
) -> list[RunEvent]:
    if not remaining:
        return []
    if summary is None:
        return list(stopped_calls.not_run(run, remaining, reason))
    return list(stopped_calls.not_run(run, remaining, reason, summary=summary))


def _after_codex_subbatch(
    run: RunContext,
    ran: Sequence[tuple[ToolCall, ToolComplete | None]],
    remaining: Sequence[ToolCall],
    context: CodexBatchContext,
    outcome: CodexBatchOutcome,
) -> list[RunEvent]:
    if ending := _control_ending(run, ran, remaining, context, outcome):
        return ending
    if run.control.has_corrections:
        outcome.redirected = outcome.ended = True
        return _skip_remaining(
            run,
            remaining,
            stopped_calls.CANCELLED_FOR_CORRECTION,
            summary=stopped_calls.NOT_RUN_CORRECTED,
        )
    return _ends_run_ending(run, ran, remaining, context, outcome)


def _control_ending(
    run: RunContext,
    ran: Sequence[tuple[ToolCall, ToolComplete | None]],
    remaining: Sequence[ToolCall],
    context: CodexBatchContext,
    outcome: CodexBatchOutcome,
) -> list[RunEvent]:
    task = run.tool_context.run_state.task
    current = tasks.find(run.connection, task.id) if task else None
    if run.control.stop_requested:
        outcome.ended = True
        return [
            *_skip_remaining(run, remaining, stopped_calls.SKIPPED),
            *stopped_calls.stop(run, context.so_far(), context.total()),
        ]
    if current and current.wait_reason == "stalled":
        outcome.ended = True
        return [
            *_skip_remaining(run, remaining, _TURN_ENDED, summary=_TURN_ENDED),
            MessageComplete("complete", current.result, usage=context.total(), stalled=True),
        ]
    if any(done is not None and done.parks for _, done in ran):
        outcome.ended = True
        return [
            *_skip_remaining(
                run, remaining, stopped_calls.PARKED, summary=stopped_calls.NOT_RUN_PARKED
            ),
            MessageComplete("yielded", "", usage=context.total(), parked=True),
        ]
    if run.control.restart_requested:
        outcome.ended = True
        return [
            *_skip_remaining(
                run, remaining, stopped_calls.RESTARTED, summary=stopped_calls.NOT_RUN_RESTARTED
            ),
            MessageComplete("yielded", "", usage=context.total(), restarting=True),
        ]
    return []


def _ends_run_ending(
    run: RunContext,
    ran: Sequence[tuple[ToolCall, ToolComplete | None]],
    remaining: Sequence[ToolCall],
    context: CodexBatchContext,
    outcome: CodexBatchOutcome,
) -> list[RunEvent]:
    ended_call = next(
        ((call, done) for call, done in ran if done is not None and done.ends_run), None
    )
    if ended_call is None:
        return []
    call, done = ended_call
    if done.ok and hands_over(run, call):
        run.control.hand_over()
    if waits_for_user(call):
        outcome.handed_over = True
    elif warm_chat_sessions.should_park(run):
        outcome.settling_warm = True
    outcome.ended = True
    return [
        *_skip_remaining(run, remaining, _TURN_ENDED, summary=_TURN_ENDED),
        MessageComplete(
            "complete",
            context.before,
            usage=context.total(),
            before_steps=bool(context.before.strip()),
            to_type=context.to_type,
        ),
    ]


@dataclass(frozen=True)
class WaveEvent[Item]:
    """One streamed tool event emitted by an in-flight parallel subscription call."""

    item: Item
    event: RunEvent


@dataclass(frozen=True)
class WaveDone[Item]:
    """Completion sentinel for one in-flight parallel subscription call."""

    item: Item
    call_id: str
    done: ToolComplete | None
    before: str
    to_type: bool | None
    error: BaseException | None = None


class ParallelWave[Item]:
    """Runs parallel-safe subscription tool calls concurrently while enforcing
    `MAX_CONCURRENCY`, per-provider serialization, and SQLite wave-ordering barriers."""

    def __init__(self, *, limit: int = MAX_CONCURRENCY) -> None:
        self._limit = limit
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._unsettled: set[str] = set()
        self._providers: dict[str, str] = {}
        self._events: asyncio.Queue[WaveEvent[Item] | WaveDone[Item]] = asyncio.Queue()
        self.has_result: bool = False

    @property
    def active(self) -> bool:
        return bool(self._unsettled)

    def can_join(self, call: ToolCall) -> bool:
        safe, provider = parallel_slot(call)
        if not safe or self.has_result or len(self._unsettled) >= self._limit:
            return False
        return provider is None or provider not in self._providers.values()

    def start(
        self,
        item: Item,
        call: ToolCall,
        stream: AsyncGenerator[RunEvent],
        *,
        before: str,
        to_type: bool | None,
    ) -> None:
        _, provider = parallel_slot(call)
        self._unsettled.add(call.call_id)
        if provider is not None:
            self._providers[call.call_id] = provider

        async def _drive() -> None:
            done: ToolComplete | None = None
            err: BaseException | None = None
            try:
                async with aclosing(stream) as each:
                    async for event in each:
                        self._events.put_nowait(WaveEvent(item, event))
                        if isinstance(event, ToolComplete):
                            done = event
            except BaseException as exc:  # noqa: BLE001 - forwarded to wave consumer
                err = exc
            finally:
                self._tasks.pop(call.call_id, None)
                self._events.put_nowait(WaveDone(item, call.call_id, done, before, to_type, err))

        self._tasks[call.call_id] = asyncio.create_task(_drive())

    async def next_event(self) -> WaveEvent[Item] | WaveDone[Item]:
        event = await self._events.get()
        if isinstance(event, WaveDone):
            self._unsettled.discard(event.call_id)
            self._providers.pop(event.call_id, None)
            self.has_result = bool(self._unsettled)
        return event

    async def cancel_all(self) -> None:
        tasks_to_cancel = list(self._tasks.values())
        self._tasks.clear()
        self._unsettled.clear()
        self._providers.clear()
        for task in tasks_to_cancel:
            task.cancel()
        if tasks_to_cancel:
            await asyncio.gather(*tasks_to_cancel, return_exceptions=True)
        while not self._events.empty():
            self._events.get_nowait()
        self.has_result = False


async def poll_wave_and_queue[QItem, WItem](
    queue: asyncio.Queue[QItem], wave: ParallelWave[WItem]
) -> tuple[WaveEvent[WItem] | WaveDone[WItem] | None, QItem | None]:
    """Wait until at least one wave event or queue item is ready without dropping either."""
    wave_task = asyncio.create_task(wave.next_event())
    queue_task = asyncio.create_task(queue.get())
    try:
        _, pending = await asyncio.wait(
            {wave_task, queue_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        for task in pending:
            with suppress(asyncio.CancelledError):
                await task
    except BaseException:
        for task in (wave_task, queue_task):
            if not task.done():
                task.cancel()
        for task in (wave_task, queue_task):
            with suppress(asyncio.CancelledError):
                await task
        raise
    else:
        wave_item = (
            wave_task.result()
            if wave_task.done() and not wave_task.cancelled() and wave_task.exception() is None
            else None
        )
        queue_item = (
            queue_task.result()
            if queue_task.done() and not queue_task.cancelled() and queue_task.exception() is None
            else None
        )
        return wave_item, queue_item
