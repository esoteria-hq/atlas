"""Which of the calls the model made in one step run at the same time: runs of read-only calls
that share no mutable state (`parallel_safe`), capped at `MAX_CONCURRENCY` in flight at once
(Hermes's `_plan_tool_batch_segments`, `agent/tool_dispatch_helpers.py`)."""

import asyncio
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from typing import cast

from atlas.store.sessions import ToolCall
from atlas.tools.registry import concrete_call, parallel_safe, parse_arguments

MAX_CONCURRENCY = 8


def _can_run_together(call: ToolCall) -> bool:
    """Whether `call` is a read-only call safe to run concurrently with neighbouring reads in one
    step, after unwrapping `CallDynamicTool` and old tool names."""
    name, arguments = concrete_call(call.name, call.arguments)
    parsed = parse_arguments(arguments)
    return parsed is not None and parallel_safe(name, parsed)


def batches(calls: Sequence[ToolCall]) -> list[list[ToolCall]]:
    """`calls` in their order, split into what runs at once: two or more neighbouring calls that
    satisfy `_can_run_together` share a batch; every other call is a batch of its own."""
    found: list[list[ToolCall]] = []
    reads: list[ToolCall] = []

    def close() -> None:
        if len(reads) > 1:
            found.append(list(reads))
        else:
            found.extend([call] for call in reads)
        reads.clear()

    for call in calls:
        if _can_run_together(call):
            reads.append(call)
            continue
        close()
        found.append([call])
    close()
    return found


async def together[Event](
    streams: Sequence[AsyncGenerator[Event]], *, limit: int = MAX_CONCURRENCY
) -> AsyncGenerator[Event]:
    """Each call's events, run concurrently (up to `limit` in flight at once) and passed on as
    they come. Closing this stream, or cancelling whatever iterates it, closes every call still
    running or queued; a call that raises raises here once the others have ended."""
    if limit < 1:
        raise ValueError("limit must be at least 1")
    done = object()
    events: asyncio.Queue[Event | object] = asyncio.Queue()
    slots = asyncio.Semaphore(limit)

    async def drive(stream: AsyncGenerator[Event]) -> None:
        try:
            async with aclosing(stream) as each, slots:
                async for event in each:
                    events.put_nowait(event)
        finally:
            events.put_nowait(done)

    running = [asyncio.create_task(drive(stream)) for stream in streams]
    try:
        left = len(running)
        while left:
            event = await events.get()
            if event is done:
                left -= 1
            else:
                yield cast(Event, event)
        for task in running:
            task.result()
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
