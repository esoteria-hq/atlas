"""One tool call run as its own task, so the run reports the call's waits on busy providers as they
start and end, while the call goes on: the wait its step shows, then the call's outcome."""

import asyncio
from collections import deque
from collections.abc import AsyncGenerator, Collection, Generator, Mapping
from contextlib import contextmanager
from dataclasses import replace

from atlas.harness.events import ProviderWait, ToolStart, ToolWaiting
from atlas.store.sessions import ToolCall
from atlas.tools.registry import ToolContext, ToolOutcome, concrete_call, dispatch, parse_arguments


def tool_start(call: ToolCall, *, at: float) -> ToolStart:
    """Describe the concrete call that will run, including deferred tool arguments."""
    name, arguments = concrete_call(call.name, call.arguments)
    return ToolStart(call.call_id, name, parse_arguments(arguments) or {}, at=at)


async def run_call(
    name: str, arguments: str, context: ToolContext, *, offered: Collection[str]
) -> AsyncGenerator[ToolWaiting | ToolOutcome]:
    """Run one call (`dispatch`, which never raises) as its own task: a ToolWaiting each time the
    wait its step shows changes, then its ToolOutcome, last. Every wait shown ends (a ToolWaiting
    with none) before the outcome. Closing the iterator, or cancelling the task iterating it,
    cancels the call."""
    waits = _Waits(context.run_state.tool_call_id)
    running = asyncio.ensure_future(
        dispatch(
            name,
            arguments,
            replace(context, run_state=replace(context.run_state, waiting=waits.waiting)),
            offered=offered,
        )
    )
    try:
        while True:
            while waits.told:
                yield waits.told.popleft()
            if running.done():
                break
            await waits.changed_or(running)
    finally:
        running.cancel()
    yield running.result()


class _Waits:
    """The waits one call is making on busy providers, and each change to the one its step shows:
    the latest still going, or none."""

    def __init__(self, call_id: str) -> None:
        self._call_id = call_id
        self._going: list[ProviderWait] = []
        self._shown: ProviderWait | None = None
        self.told: deque[ToolWaiting] = deque()
        self._changed = asyncio.Event()

    @contextmanager
    def waiting(
        self,
        provider: str,
        reason: str,
        seconds: float,
        *,
        permission: Mapping[str, str] | None = None,
    ) -> Generator[None]:
        """The call waits on `provider` while inside this block; on a Mac's `permission`, when
        it waits for macOS to let Atlas in."""
        wait = ProviderWait(provider, reason, seconds, permission)
        self._going.append(wait)
        self._show()
        try:
            yield
        finally:
            self._going.remove(wait)
            self._show()

    async def changed_or(self, running: asyncio.Future[ToolOutcome]) -> None:
        """Return once there is a change to report or the call is done."""
        if self.told:
            return
        self._changed.clear()
        changed = asyncio.ensure_future(self._changed.wait())
        try:
            await asyncio.wait({changed, running}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            changed.cancel()

    def _show(self) -> None:
        latest = self._going[-1] if self._going else None
        if latest != self._shown:
            self._shown = latest
            self.told.append(ToolWaiting(self._call_id, latest))
            self._changed.set()
