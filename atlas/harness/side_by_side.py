"""Several reads of one app in one step: which may run side by side, as their tool declares
(`InARun.side_by_side`), and their results saved in the order the model called them."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import aclosing

from atlas.store.sessions import ToolCall
from atlas.tools.registry import ToolContext, concrete_call, in_a_run, parse_arguments

type Turn = Callable[[], Awaitable[object]]


async def at_once() -> None:
    """The turn of a call that waits for no other."""


def may_run_beside(call: ToolCall, context: ToolContext) -> bool:
    name, arguments = concrete_call(call.name, call.arguments)
    allowed = in_a_run(name).side_by_side
    return allowed is not None and allowed(parse_arguments(arguments) or {}, context)


def saved_in_order[Event](
    calls: Sequence[ToolCall], run: Callable[[ToolCall, Turn | None], AsyncGenerator[Event]]
) -> list[AsyncGenerator[Event]]:
    """Each call's `run`, given its turn to await before it saves its result or asks a busy provider
    again: for a tool whose calls may run side by side, the end of the one before it."""
    streams: list[AsyncGenerator[Event]] = []
    turn: Turn | None = None
    for call in calls:
        if in_a_run(concrete_call(call.name, call.arguments)[0]).side_by_side is None:
            streams.append(run(call, None))
            continue
        ended = asyncio.Event()
        streams.append(_ending(run(call, turn), ended))
        turn = ended.wait
    return streams


async def _ending[Event](
    stream: AsyncGenerator[Event], ended: asyncio.Event
) -> AsyncGenerator[Event]:
    try:
        async with aclosing(stream) as events:
            async for event in events:
                yield event
    finally:
        ended.set()
