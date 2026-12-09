"""Which of the calls the model made in one step run at the same time: runs of calls that only read
without mutating shared state (Hermes's `_plan_tool_batch_segments` and
`_PARALLEL_SAFE_TOOLS`, `agent/tool_dispatch_helpers.py`)."""

import asyncio
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from typing import cast

from atlas.store.sessions import ToolCall
from atlas.tools.registry import concrete_call

TOGETHER = frozenset(
    {
        "WebSearch",
        "WebFetch",
        "Read",
        "SearchFiles",
        "SearchConnectedFiles",
        "ReadConnectedFile",
        "SearchComputerFiles",
        "ListComputerFolder",
        "SearchEmailThreads",
        "ReadEmailThread",
        "FindContacts",
        "ListCalendarEvents",
        "FindFreeTime",
        "SearchSlack",
        "ReadSlackConversation",
        "FindSlackPeopleAndChannels",
        "SearchLinear",
        "ReadLinearIssue",
        "ReadLinearProject",
        "ListLinearComments",
        "SearchNotion",
        "ReadNotionPage",
        "ListNotionBlocks",
        "FindNotionRows",
        "ListGitHubRepositories",
        "ReadFigmaFile",
        "ListFigmaFileItems",
        "SearchRolodex",
        "ReadRolodexFile",
        "RecallMemory",
        "SearchPastChats",
        "ReadTranscript",
        "GetDynamicTools",
    }
)


def batches(calls: Sequence[ToolCall]) -> list[list[ToolCall]]:
    """`calls` in their order, split into what runs at once: two or more neighbouring calls in
    `TOGETHER` share a batch; every other call is a batch of its own."""
    found: list[list[ToolCall]] = []
    reads: list[ToolCall] = []

    def close() -> None:
        if len(reads) > 1:
            found.append(list(reads))
        else:
            found.extend([call] for call in reads)
        reads.clear()

    for call in calls:
        name, _ = concrete_call(call.name, call.arguments)
        if name in TOGETHER:
            reads.append(call)
            continue
        close()
        found.append([call])
    close()
    return found


async def together[Event](streams: Sequence[AsyncGenerator[Event]]) -> AsyncGenerator[Event]:
    """Each call's events, run at the same time and passed on as they come. Closing this stream, or
    cancelling whatever iterates it, closes every call still running; a call that raises raises here
    once the others have ended."""
    done = object()
    events: asyncio.Queue[Event | object] = asyncio.Queue()

    async def drive(stream: AsyncGenerator[Event]) -> None:
        try:
            async with aclosing(stream) as each:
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
