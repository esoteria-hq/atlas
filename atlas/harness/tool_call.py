"""One tool call run as its own task, so the run reports what the call's step shows while the call
goes on: its waits on busy providers as they start and end, and what it prints as it prints it
(an Atlas Code shell command's output), then the call's outcome."""

import asyncio
from collections import deque
from collections.abc import AsyncGenerator, Collection, Generator, Mapping
from contextlib import contextmanager
from dataclasses import replace

from atlas.harness.events import ProviderWait, ToolOutputDelta, ToolStart, ToolWaiting
from atlas.store.sessions import ToolCall
from atlas.tools.registry import ToolContext, ToolOutcome, concrete_call, dispatch, parse_arguments

# The longest piece of output one ToolOutputDelta carries; pieces not yet reported join up to it.
OUTPUT_PIECE_CHARS = 4_096
# The most output one call streams live; its outcome carries the rest (spilled when large).
OUTPUT_STREAMED_CHARS = 256_000
OUTPUT_CUT = "\n… (more output; the step's result has the rest)\n"


def tool_start(call: ToolCall, *, at: float) -> ToolStart:
    """Describe the concrete call that will run, including deferred tool arguments."""
    name, arguments = concrete_call(call.name, call.arguments)
    return ToolStart(call.call_id, name, parse_arguments(arguments) or {}, at=at)


async def run_call(
    name: str, arguments: str, context: ToolContext, *, offered: Collection[str]
) -> AsyncGenerator[ToolWaiting | ToolOutputDelta | ToolOutcome]:
    """Run one call (`dispatch`, which never raises) as its own task: a ToolWaiting each time the
    wait its step shows changes and a ToolOutputDelta for each piece it prints
    (`RunContext.emit_output`), in order, then its ToolOutcome, last. Every wait shown ends (a
    ToolWaiting with none) before the outcome. Closing the iterator, or cancelling the task
    iterating it, cancels the call."""
    waits = _Waits(context.run_state.tool_call_id)
    running = asyncio.ensure_future(
        dispatch(
            name,
            arguments,
            replace(
                context,
                run_state=replace(
                    context.run_state, waiting=waits.waiting, emit_output=waits.output
                ),
            ),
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
    """What one call's step shows as it runs: the waits the call is making on busy providers, each
    change to the one its step shows (the latest still going, or none), and what it prints."""

    def __init__(self, call_id: str) -> None:
        self._call_id = call_id
        self._going: list[ProviderWait] = []
        self._shown: ProviderWait | None = None
        self._streamed = 0
        self.told: deque[ToolWaiting | ToolOutputDelta] = deque()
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

    def output(self, chunk: str) -> None:
        """The call printed `chunk`: report it in pieces of at most OUTPUT_PIECE_CHARS, joined to
        the last piece not yet reported, until the call has streamed OUTPUT_STREAMED_CHARS, then
        once that there is more. Called on the run's event loop."""
        if not chunk or self._streamed > OUTPUT_STREAMED_CHARS:
            return
        left = OUTPUT_STREAMED_CHARS - self._streamed
        self._streamed += len(chunk)
        if len(chunk) > left:
            chunk = chunk[:left] + OUTPUT_CUT
        last = self.told[-1] if self.told else None
        if isinstance(last, ToolOutputDelta) and len(last.chunk) < OUTPUT_PIECE_CHARS:
            room = OUTPUT_PIECE_CHARS - len(last.chunk)
            self.told[-1] = replace(last, chunk=last.chunk + chunk[:room])
            chunk = chunk[room:]
        for start in range(0, len(chunk), OUTPUT_PIECE_CHARS):
            piece = chunk[start : start + OUTPUT_PIECE_CHARS]
            self.told.append(ToolOutputDelta(self._call_id, piece))
        self._changed.set()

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
