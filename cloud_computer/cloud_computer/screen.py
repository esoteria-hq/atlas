"""The Screen: the rep watches the cloud computer's virtual screen live, and takes it over.

The virtual screen is Xvnc, listening only on a local Unix socket (no TCP port); this service
bridges it to a WebSocket. A viewer gets in with a ticket the rep's profile asked for, good once
and for `ticket_life` seconds. What the screen sends reaches the viewer untouched; what the viewer
sends passes `RfbClientFilter`, which drops every input message (keys, pointer, clipboard, resize)
unless the rep holds control, so watching never disturbs Atlas.

`RfbClientFilter` follows Hermes's `tools/bot_desktop/rfb_filter.py` (THIRD_PARTY_NOTICES.md).
"""

import asyncio
import contextlib
import json
import os
import secrets
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from starlette.websockets import WebSocket, WebSocketDisconnect

from cloud_computer.file_flags import NOFOLLOW


class ControlHeld(Exception):
    """The rep's protected hold prevents automation."""


class Control:
    """An explicit, persisted login hold; user input waits for automation to drain."""

    def __init__(self, *, state_file: Path | None = None) -> None:
        self._holder: Literal["atlas", "rep"] = "atlas"
        self._epoch = 0
        # Take overs asked for, counted as each begins (`interrupt`), before control switches.
        self._interrupted = 0
        self._state_file = state_file
        self._active = 0
        self._drained = asyncio.Event()
        self._drained.set()
        self._handoff = asyncio.Lock()
        # The task is going (`retire`): no automation starts again.
        self._retired = False
        if state_file and state_file.exists():
            try:
                stored = json.loads(state_file.read_text())
                self._holder = "rep" if stored.get("holder") != "atlas" else "atlas"
                self._epoch = int(stored["epoch"])
            except (ValueError, KeyError, OSError):
                self._holder = "rep"

    @property
    def holder(self) -> Literal["atlas", "rep"]:
        return self._holder

    @property
    def epoch(self) -> int:
        return self._epoch

    @property
    def authority(self) -> int:
        """What Atlas's input under way checks between its steps: it changes when control
        switches and as soon as a Take over is asked for (`interrupt`), so a long typing run stops
        at its next check instead of the Take over waiting for it."""
        return self._epoch + self._interrupted

    def interrupt(self) -> None:
        """A Take over is asked for: Atlas's input under way stops at its next check. The epoch
        the engine and the Screen read changes only when control switches."""
        self._interrupted += 1

    @property
    def may_input(self) -> bool:
        return self._holder == "rep" and self._active == 0

    @asynccontextmanager
    async def automation(self) -> AsyncGenerator[int]:
        if self._holder == "rep" or self._retired:
            raise ControlHeld
        epoch = self._epoch
        self._active += 1
        self._drained.clear()
        try:
            yield epoch
        finally:
            self._active -= 1
            if self._active == 0:
                self._drained.set()

    async def take_over_safely(self) -> None:
        async with self._handoff:
            self.take_over()
            await self._drained.wait()

    async def hand_back_safely(self) -> None:
        async with self._handoff:
            await self._drained.wait()
            self.hand_back()

    async def retire(self) -> None:
        """The task's browser is closing (its task stopped or deleted): Atlas's input under way
        stops at its next check, none starts again, and this waits for what began to end. Who
        holds the task doesn't change: only Take over and Hand back move it, and the engine hears
        each (.scratch/state-machines/issues/14-cloud-computer-state.md)."""
        async with self._handoff:
            self._retired = True
            self.interrupt()
            await self._drained.wait()

    def take_over(self) -> None:
        if self.holder != "rep":
            self._switch("rep")

    def hand_back(self) -> None:
        if self.holder != "atlas":
            self._switch("atlas")

    def invalidate(self) -> None:
        """Advance authority while preserving the rep's explicit private hold."""
        self._switch(self.holder)

    def _switch(self, holder: Literal["atlas", "rep"]) -> None:
        self._holder = holder
        self._epoch += 1
        if self._state_file:
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._state_file.with_suffix(".tmp")
            descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | NOFOLLOW, 0o600)
            with os.fdopen(descriptor, "w") as file:
                json.dump({"holder": holder, "epoch": self._epoch}, file)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(self._state_file)


class Tickets:
    """Single-use tickets for the Screen's socket."""

    def __init__(self, *, life: float = 30.0, clock: Callable[[], float] = time.monotonic) -> None:
        self._life = life
        self._clock = clock
        self._issued: dict[str, tuple[float, str | None]] = {}

    def clear(self) -> None:
        self._issued.clear()

    def issue(self, task_id: str | None = None) -> str:
        now = self._clock()
        self._issued = {
            ticket: at for ticket, at in self._issued.items() if now - at[0] < self._life
        }
        ticket = secrets.token_urlsafe(24)
        self._issued[ticket] = (now, task_id)
        return ticket

    def owner(self, ticket: str | None) -> str | None:
        issued = self._issued.get(ticket or "")
        return issued[1] if issued else None

    def redeem(self, ticket: str | None) -> bool:
        """Whether `ticket` was issued, unused and still young; it can't be used again."""
        issued = self._issued.pop(ticket or "", None)
        return issued is not None and self._clock() - issued[0] < self._life


async def bridge(
    viewer: WebSocket,
    screen: Path,
    control: Control,
    on_input: Callable[[], None] = lambda: None,
    *,
    may_input: Callable[[], bool] = lambda: True,
    connected: Callable[[], bool] = lambda: True,
    disconnected: asyncio.Event | None = None,
) -> None:
    """Pump the virtual screen to the accepted `viewer` and its filtered bytes back, until either
    side closes: input only while the rep holds control."""
    reader, writer = await asyncio.open_unix_connection(screen)
    gate = RfbClientFilter(lambda: control.may_input and may_input(), on_input=on_input)

    async def screen_to_viewer() -> None:
        while chunk := await reader.read(65_536):
            if not connected():
                return
            await viewer.send_bytes(chunk)

    async def viewer_to_screen() -> None:
        while True:
            message = await viewer.receive()
            if message["type"] == "websocket.disconnect":
                return
            sent = message.get("bytes") or (message.get("text") or "").encode()
            if not connected():
                return
            writer.write(gate.feed(sent))
            await writer.drain()

    async def watch_fence() -> None:
        await (disconnected or asyncio.Event()).wait()

    pumps = [
        asyncio.ensure_future(screen_to_viewer()),
        asyncio.ensure_future(viewer_to_screen()),
        asyncio.ensure_future(watch_fence()),
    ]
    try:
        await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
    except (ValueError, WebSocketDisconnect, OSError):
        pass
    finally:
        for pump in pumps:
            pump.cancel()
        for pump in pumps:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await pump
        writer.close()
        with contextlib.suppress(Exception):
            await viewer.close()


# KeyEvent, PointerEvent, ClientCutText, SetDesktopSize, QEMU Extended KeyEvent.
_INPUT_TYPES = {4, 5, 6, 251, 255}
# Fixed-length client messages: type -> total length, the type byte included.
_FIXED = {
    0: 20,  # SetPixelFormat
    3: 10,  # FramebufferUpdateRequest
    4: 8,  # KeyEvent
    5: 6,  # PointerEvent
    150: 10,  # EnableContinuousUpdates
    255: 12,  # QEMU message; sub-type 0, Extended KeyEvent, is the only one noVNC sends
}
_SET_ENCODINGS = 2
_CLIENT_CUT_TEXT = 6
_FENCE = 248
_SET_DESKTOP_SIZE = 251
# TigerVNC's default MaxCutText, which the screen's unit passes too: a client-declared length past
# it would have the bridge buffer up to 2 GiB for a viewer that may not even send input.
_MAX_CUT_TEXT = 256 * 1024


class RfbClientFilter:
    """Feed it what the viewer sent (any chunking); it gives back what may reach the screen.

    The handshake is fixed-size with `-SecurityTypes None` (12-byte version, 1-byte security
    choice, 1-byte ClientInit, forced to shared so a viewer never pushes another off), then each
    message is framed by its type. `may_send_input` is asked per message, so taking over or
    handing back applies to the very next key or click. A message that can't be framed (an
    unknown type, an oversized clipboard) raises ValueError: the bridge closes, the viewer
    reconnects.
    """

    def __init__(
        self, may_send_input: Callable[[], bool], on_input: Callable[[], None] | None = None
    ) -> None:
        self._may_send_input = may_send_input
        self._on_input = on_input
        self._buffer = bytearray()
        self._handshake_left = 12 + 1 + 1

    def feed(self, chunk: bytes) -> bytes:
        self._buffer += chunk
        passed = bytearray()
        if self._handshake_left:
            take = min(self._handshake_left, len(self._buffer))
            head = bytes(self._buffer[:take])
            if take and take == self._handshake_left:
                head = head[:-1] + b"\x01"
            passed += head
            del self._buffer[:take]
            self._handshake_left -= take
            if self._handshake_left:
                return bytes(passed)
        while self._buffer:
            length = self._message_length()
            if length is None or len(self._buffer) < length:
                break
            message = bytes(self._buffer[:length])
            del self._buffer[:length]
            if message[0] in _INPUT_TYPES:
                if not self._may_send_input():
                    continue
                if self._on_input is not None:
                    self._on_input()
            passed += message
        return bytes(passed)

    def _message_length(self) -> int | None:
        kind = self._buffer[0]
        if kind in _FIXED:
            return _FIXED[kind]
        if kind == _SET_ENCODINGS:
            if len(self._buffer) < 4:
                return None
            return 4 + 4 * int.from_bytes(self._buffer[2:4], "big")
        if kind == _CLIENT_CUT_TEXT:
            if len(self._buffer) < 8:
                return None
            # Extended clipboard (RFB 3.8 and TigerVNC): a negative length, |n| bytes follow.
            declared = abs(int.from_bytes(self._buffer[4:8], "big", signed=True))
            if declared > _MAX_CUT_TEXT:
                raise ValueError("clipboard message too large")
            return 8 + declared
        if kind == _FENCE:
            if len(self._buffer) < 9:
                return None
            return 9 + self._buffer[8]
        if kind == _SET_DESKTOP_SIZE:
            if len(self._buffer) < 8:
                return None
            return 8 + 16 * self._buffer[6]
        # Forwarding blind would let an input message hide behind an unframed one.
        raise ValueError(f"unknown RFB client message type {kind}")
