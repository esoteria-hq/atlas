"""Which of the calls the model made in one step run at the same time: runs of read-only calls
that share no mutable state (`parallel_safe`), keeping rate-limited external provider families
sequential within a batch and capped at `MAX_CONCURRENCY` in flight at once (Hermes's
`_plan_tool_batch_segments`, `agent/tool_dispatch_helpers.py`)."""

import asyncio
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing
from typing import cast

from atlas.store.sessions import ToolCall
from atlas.tools.registry import concrete_call, parallel_safe, parse_arguments

MAX_CONCURRENCY = 8

# External connectors with per-account rate limits or stop-before-next expectations: at most one
# call per provider family runs in a parallel batch, while calls across different providers and
# local/web reads still run together.
_PROVIDER_GROUP: dict[str, str] = {
    "SearchEmailThreads": "mail",
    "ReadEmailThread": "mail",
    "FindContacts": "contacts",
    "ListCalendarEvents": "calendar",
    "FindFreeTime": "calendar",
    "SearchConnectedFiles": "drive",
    "ReadConnectedFile": "drive",
    "SearchSlack": "slack",
    "ReadSlackConversation": "slack",
    "FindSlackPeopleAndChannels": "slack",
    "SearchLinear": "linear",
    "ReadLinearIssue": "linear",
    "ReadLinearProject": "linear",
    "ListLinearComments": "linear",
    "SearchNotion": "notion",
    "ReadNotionPage": "notion",
    "ListNotionBlocks": "notion",
    "FindNotionRows": "notion",
    "ListGitHubRepositories": "github",
    "ReadFigmaFile": "figma",
    "ListFigmaFileItems": "figma",
}


def _parallel_name(call: ToolCall) -> str | None:
    """Concrete tool name when `call` is a read-only call safe to run concurrently with
    neighbouring reads in one step, after unwrapping `CallDynamicTool` and old tool names."""
    name, arguments = concrete_call(call.name, call.arguments)
    parsed = parse_arguments(arguments)
    if parsed is None or not parallel_safe(name, parsed):
        return None
    return name


def parallel_slot(call: ToolCall) -> tuple[bool, str | None]:
    """Return `(is_parallel_safe, provider_group)` for `call`."""
    name = _parallel_name(call)
    if name is None:
        return False, None
    return True, _PROVIDER_GROUP.get(name)


def batches(
    calls: Sequence[ToolCall], *, side_by_side: Callable[[ToolCall], bool] = lambda _: False
) -> list[list[ToolCall]]:
    """`calls` in their order, split into what runs at once: neighbouring calls that satisfy
    `_parallel_name` share a batch as long as no rate-limited external provider family appears
    twice in the same batch, unless all its calls there may go `side_by_side` (`MAX_CONCURRENCY` a
    batch, so a Stop between batches still spares the rest); every other call is a batch of its
    own."""
    found: list[list[ToolCall]] = []
    reads: list[ToolCall] = []
    seen_providers: dict[str, list[ToolCall]] = {}

    def close() -> None:
        if len(reads) > 1:
            found.append(list(reads))
        else:
            found.extend([call] for call in reads)
        reads.clear()
        seen_providers.clear()

    for call in calls:
        name = _parallel_name(call)
        if name is not None:
            provider = _PROVIDER_GROUP.get(name)
            if provider is not None:
                earlier = seen_providers.get(provider, [])
                if earlier and (
                    len(earlier) >= MAX_CONCURRENCY
                    or not (side_by_side(earlier[-1]) and side_by_side(call))
                ):
                    close()
                seen_providers.setdefault(provider, []).append(call)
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
