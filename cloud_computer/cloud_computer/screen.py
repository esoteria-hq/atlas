"""The Screen: the user watches the cloud computer's virtual screen live, and takes it over.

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
    """The user's protected hold prevents automation."""


class Control:
    """An explicit, persisted login hold; user input waits for automation to drain."""

    def __init__(self, *, state_file: Path | None = None) -> None:
        self._holder: Literal["atlas", "rep"] = "atlas"
        self._epoch = 0
        self._interrupted = 0
        self._state_file = state_file
        self._active = 0
        self._drained = asyncio.Event()
        self._drained.set()
        self._handoff = asyncio.Lock()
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
        """The user holds the task once Atlas's input under way has drained."""
        async with self._handoff:
            self._hand_to("rep")
            await self._drained.wait()

    async def hand_back_safely(self) -> None:
        """Atlas holds the task once the user's input under way has drained."""
        async with self._handoff:
            await self._drained.wait()
            self._hand_to("atlas")

    def hand_back_if_unchanged(self, epoch: int | None) -> None:
        """Atlas takes back a task that something of its own gave the user at `epoch`, unless
        control switched since: the user then holds it by their own Take over, which only their
        Hand back ends. Atlas never inputs while the user holds it, so nothing waits to drain."""
        if self._holder == "rep" and self._epoch == epoch:
            self._hand_to("atlas")

    async def retire(self) -> None:
        """The task's browser is closing (its task stopped or deleted): Atlas's input under way
        stops at its next check, none starts again, and this waits for what began to end. Who
        holds the task doesn't change."""
        async with self._handoff:
            self._retired = True
            self.interrupt()
            await self._drained.wait()

    def _hand_to(self, holder: Literal["atlas", "rep"]) -> None:
        if self._holder != holder:
            self._switch(holder)

    def invalidate(self) -> None:
        """Advance authority while preserving the user's explicit private hold."""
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
    side closes: input only while the user holds control."""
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
# TigerVNC's default MaxCutText, which the screen's unit passes too.
_MAX_CUT_TEXT = 256 * 1024


class RfbClientFilter:
    """Feed it what the viewer sent (any chunking); it gives back what may reach the screen.
    `may_send_input` is asked per message; one that can't be framed raises ValueError."""

    def __init__(
        self, may_send_input: Callable[[], bool], on_input: Callable[[], None] | None = None
    ) -> None:
        self._may_send_input = may_send_input
        self._on_input = on_input
        self._buffer = bytearray()
        # With -SecurityTypes None: a 12-byte version, a 1-byte security choice, 1-byte ClientInit.
        self._handshake_left = 12 + 1 + 1

    def feed(self, chunk: bytes) -> bytes:
        self._buffer += chunk
        passed = bytearray()
        if self._handshake_left:
            take = min(self._handshake_left, len(self._buffer))
            head = bytes(self._buffer[:take])
            # ClientInit's shared flag forced on, so the server never drops the other viewers.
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
        raise ValueError(f"unknown RFB client message type {kind}")
