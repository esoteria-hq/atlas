"""WS /device: a Device's line, over which the engine asks that computer to read or do something
there (docs/adr/2026-10-10-the-server-asks-the-reps-mac-over-a-line-the-mac-opens.md).

See docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md."""

import asyncio
import itertools
import json
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, cast

from fastapi import FastAPI, WebSocket
from pydantic import TypeAdapter, ValidationError
from starlette.websockets import WebSocketState

from atlas.api.auth import accept_with_bearer
from atlas.api.contracts.device import (
    DeviceActive,
    DeviceAsk,
    DeviceCancel,
    DeviceCodingJobEnded,
    DeviceCodingJobHeard,
    DeviceCodingJobProgress,
    DeviceConnectors,
    DeviceFrame,
    DeviceHello,
    DeviceMacRoute,
    DeviceReady,
    DeviceRefusal,
    DeviceScreenAborted,
    DeviceTimezone,
)
from atlas.api.contracts.mac_coding_jobs import CodingJobOnTheMac, CodingProgressOnTheMac
from atlas.api.contracts.registry import DEVICE_METHODS
from atlas.bearer import named_device
from atlas.devices.devices import (
    Devices,
    JsonObject,
    LineLost,
    LineSaid,
    OnTheLine,
    Refused,
)

logger = logging.getLogger(__name__)

_frames: TypeAdapter[DeviceFrame] = TypeAdapter(DeviceFrame)
_BAD_FRAME = 1003
_SIGNED_OUT = 1008


class _BadFrame(Exception):
    pass


@dataclass(frozen=True)
class _Answer:
    id: str
    result: JsonObject


# Told what each Device's line says once the engine has answered it: the Device as it is now,
# what it said, and what was switched on there before.
type Heard = Callable[[OnTheLine, LineSaid, frozenset[str]], None]
# Told each coding job's end a Device says, as it says it.
type CodingEnded = Callable[[OnTheLine, CodingJobOnTheMac], None]
# Told each coding job's live progress snapshot a Device pushes while it runs.
type CodingProgress = Callable[[OnTheLine, CodingProgressOnTheMac], None]
# Told each foreground screen-control abort a Device reports, as it arrives.
type ScreenAborted = Callable[[OnTheLine, DeviceScreenAborted], None]


@dataclass(frozen=True)
class CodingCallbacks:
    """Coding-job callbacks notified when a Device reports a job ending or live progress."""

    ended: CodingEnded | None = None
    progress: CodingProgress | None = None


@dataclass(frozen=True)
class _DeviceCallbacks:
    heard: Heard
    coding_ended: CodingEnded
    coding_progress: CodingProgress
    screen_aborted: ScreenAborted


def add_device_routes(
    app: FastAPI,
    devices: Devices,
    heard: Heard | None = None,
    coding: CodingCallbacks | None = None,
    screen_aborted: ScreenAborted | None = None,
) -> None:
    """WS /device. `heard` is told each hello, switch and `active` once it is answered, and each
    line closing; `coding`, each coding job end and live progress frame a Device tells;
    `screen_aborted`, each foreground screen-control abort frame."""
    callbacks = _DeviceCallbacks(
        heard=heard or _nobody,
        coding_ended=(coding.ended if coding and coding.ended else _no_coding),
        coding_progress=(coding.progress if coding and coding.progress else _no_coding_progress),
        screen_aborted=screen_aborted or _no_screen_abort,
    )

    @app.websocket("/device")
    async def device_line(socket: WebSocket) -> None:
        await accept_with_bearer(socket)
        line = _SocketLine(socket)
        try:
            await _serve(
                line,
                devices,
                callbacks,
                named_device(socket.headers, "desktop"),
            )
        except _Gone:
            pass
        except _BadFrame:
            await _close(socket, _BAD_FRAME)
        finally:
            line.lost()


async def _serve(
    line: "_SocketLine",
    devices: Devices,
    callbacks: _DeviceCallbacks,
    signed_in_as: str | None,
) -> None:
    hello = await line.receive()
    if not isinstance(hello, DeviceHello):
        raise _BadFrame
    device = devices.attach(
        hello.device_id,
        name=hello.name,
        platform=hello.platform,
        connectors=hello.connectors,
        line=line,
        files_open=hello.files_open,
    )
    devices.signed_in(device, signed_in_as)
    devices.route_switched(device, hello.mac_route)
    if hello.timezone:
        devices.zoned(device, hello.timezone)
    try:
        await line.send(DeviceReady())
        callbacks.heard(device, "hello", frozenset())
        while True:
            frame = await line.receive()
            before, open_before = device.connectors, device.files_open
            _take(frame, line, devices, device)
            await _notify_frame(frame, line, device, callbacks, (before, open_before))
    except _Gone as gone:
        if gone.code == _SIGNED_OUT:
            devices.signed_out(device)
    finally:
        devices.detach(device)
        callbacks.heard(device, "gone", device.connectors)


async def _notify_frame(
    frame: "DeviceFrame | _Answer",
    line: "_SocketLine",
    device: OnTheLine,
    callbacks: _DeviceCallbacks,
    previous: tuple[frozenset[str], frozenset[str] | None],
) -> None:
    before, open_before = previous
    if isinstance(frame, DeviceConnectors):
        await line.send(DeviceReady())
        same = before == device.connectors and open_before == device.files_open
        if not same or device.files_open is None:
            callbacks.heard(device, "connectors", before)
    elif isinstance(frame, DeviceTimezone | DeviceMacRoute):
        await line.send(DeviceReady())
    elif isinstance(frame, DeviceActive):
        callbacks.heard(device, "active", before)
    elif isinstance(frame, DeviceCodingJobEnded):
        callbacks.coding_ended(device, frame.job)
        await line.send(DeviceCodingJobHeard(job_id=frame.job.job_id))
    elif isinstance(frame, DeviceCodingJobProgress):
        callbacks.coding_progress(device, frame.progress)
    elif isinstance(frame, DeviceScreenAborted):
        callbacks.screen_aborted(device, frame)


def _nobody(device: OnTheLine, said: LineSaid, before: frozenset[str]) -> None:
    pass


def _no_coding(device: OnTheLine, said: CodingJobOnTheMac) -> None:
    pass


def _no_coding_progress(device: OnTheLine, said: CodingProgressOnTheMac) -> None:
    pass


def _no_screen_abort(device: OnTheLine, said: DeviceScreenAborted) -> None:
    pass


def _take(
    frame: "DeviceFrame | _Answer", line: "_SocketLine", devices: Devices, device: OnTheLine
) -> None:
    if isinstance(frame, DeviceConnectors):
        devices.switched(device, frame.connectors, frame.files_open)
    elif isinstance(frame, DeviceTimezone):
        devices.zoned(device, frame.timezone)
    elif isinstance(frame, DeviceMacRoute):
        devices.route_switched(device, frame.on)
    elif isinstance(frame, DeviceActive):
        devices.active(device)
    elif isinstance(frame, DeviceCodingJobEnded | DeviceCodingJobProgress):
        pass
    elif isinstance(frame, DeviceScreenAborted):
        devices.screen_leases.mark_aborted(device.device_id, frame.lease_id, frame.reason)
    elif isinstance(frame, _Answer | DeviceRefusal):
        line.settle(frame)
    else:
        raise _BadFrame


class _Gone(Exception):
    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


class _SocketLine:
    def __init__(self, socket: WebSocket) -> None:
        self._socket = socket
        self._ids = itertools.count(1)
        self._waiting: dict[str, tuple[str, asyncio.Future[JsonObject]]] = {}
        self._closed = False

    async def ask(self, method: str, params: JsonObject) -> JsonObject:
        contract = DEVICE_METHODS[method]
        ask_id = str(next(self._ids))
        frame = DeviceAsk.model_validate(
            {"id": ask_id, "method": method, "params": contract.params.model_validate(params)}
        )
        if self._closed:
            raise LineLost(reached=False)
        answered: asyncio.Future[JsonObject] = asyncio.get_running_loop().create_future()
        self._waiting[ask_id] = (method, answered)
        sent = False
        try:
            await self.send(frame)
            sent = True
            return await answered
        except asyncio.CancelledError:
            if sent and not self._closed and (not answered.done() or answered.cancelled()):
                with suppress(Exception):
                    async with asyncio.timeout(1):
                        await self.send(DeviceCancel(id=ask_id))
            raise
        finally:
            self._waiting.pop(ask_id, None)

    def settle(self, frame: _Answer | DeviceRefusal) -> None:
        waiting = self._waiting.get(frame.id)
        if waiting is None or waiting[1].done():
            logger.warning("a Device answered an ask nobody is waiting on")
            return
        method, answered = waiting
        if isinstance(frame, DeviceRefusal):
            answered.set_exception(Refused(frame.code, frame.message))
            return
        try:
            result = DEVICE_METHODS[method].result.model_validate(frame.result)
        except ValidationError:
            logger.warning("a Device's answer to %s didn't fit its contract", method)
            answered.set_exception(Refused("failed", "The Mac's answer didn't make sense."))
            return
        answered.set_result(result.model_dump())

    def lost(self) -> None:
        self._closed = True
        for _, answered in self._waiting.values():
            if not answered.done():
                answered.set_exception(LineLost())

    async def send(
        self, frame: DeviceAsk | DeviceCancel | DeviceReady | DeviceCodingJobHeard
    ) -> None:
        try:
            exclude = (
                {"params": {"whole_disk"}}
                if isinstance(frame, DeviceAsk)
                and "whole_disk" not in frame.params.model_fields_set
                and getattr(frame.params, "whole_disk", None) is False
                else None
            )
            await self._socket.send_text(frame.model_dump_json(exclude=exclude))
        except (RuntimeError, OSError) as error:
            # The socket buffers a frame and then drains it, so one that failed may have gone out.
            raise LineLost from error

    async def receive(self) -> DeviceFrame | _Answer:
        message = await self._socket.receive()
        if message["type"] == "websocket.disconnect":
            raise _Gone(int(message.get("code", 1000)))
        text = message.get("text")
        if text is None:
            raise _BadFrame
        try:
            raw: object = json.loads(text)
        except json.JSONDecodeError as error:
            raise _BadFrame from error
        answer = _answer(raw)
        if answer is not None:
            return answer
        try:
            return _frames.validate_python(raw)
        except ValidationError as error:
            raise _BadFrame from error


def _answer(raw: object) -> _Answer | None:
    if not isinstance(raw, dict):
        return None
    frame = cast(dict[str, Any], raw)
    if frame.get("type") != "answer" or set(frame) != {"type", "id", "result"}:
        return None
    if not isinstance(frame["id"], str) or not isinstance(frame["result"], dict):
        return None
    return _Answer(frame["id"], cast(JsonObject, frame["result"]))


async def _close(socket: WebSocket, code: int) -> None:
    if WebSocketState.DISCONNECTED not in (socket.client_state, socket.application_state):
        await socket.close(code)
