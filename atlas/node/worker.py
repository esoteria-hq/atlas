"""Outbound WebSocket worker loop for headless `atlas node` over WS `/device`."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast
from urllib.parse import urlsplit, urlunsplit

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from atlas.api.contracts.device import DeviceHello, DevicePlatform, DeviceRefusal
from atlas.node.handlers import JsonObject, NodeDispatcher, NodeRefusal

logger = logging.getLogger(__name__)

_TOKEN_ENDED = 1008
_INITIAL_BACKOFF_S = 1.0
_MAX_BACKOFF_S = 30.0
_MAX_WS_BYTES = 16 * 1024 * 1024
_READY_TIMEOUT_S = 15.0

type WaitFn = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class NodeConfig:
    """Runtime settings for one headless `atlas node` worker."""

    server_url: str
    token: str = field(repr=False)
    device_id: str
    name: str
    root: Path | None = None
    once: bool = False


def current_platform() -> DevicePlatform:
    """Return the wire platform literal for the host running `atlas node`."""
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    return "linux"


def device_ws_url(server_url: str) -> str:
    """Convert an engine `http(s)://...` base URL to its `/device` WebSocket URL."""
    parts = urlsplit(server_url.strip())
    scheme = parts.scheme.lower()
    if scheme == "https":
        ws_scheme = "wss"
    elif scheme == "http":
        ws_scheme = "ws"
    elif scheme in ("ws", "wss"):
        ws_scheme = scheme
    else:
        raise ValueError(f"Unsupported engine URL scheme: {server_url!r}")
    if not parts.netloc:
        raise ValueError(f"Engine URL has no host: {server_url!r}")
    base_path = parts.path.rstrip("/")
    path = base_path if base_path.endswith("/device") else f"{base_path}/device"
    return urlunsplit((ws_scheme, parts.netloc, path, "", ""))


def _close_code(error: ConnectionClosed) -> int | None:
    if error.rcvd is not None:
        return int(error.rcvd.code)
    return None


class _SessionRunner:
    """Owns in-flight ask tasks and serialized writes for one live `/device` socket."""

    def __init__(
        self,
        ws: ClientConnection,
        dispatcher: NodeDispatcher,
        stop_event: asyncio.Event | None,
    ) -> None:
        self._ws = ws
        self._dispatcher = dispatcher
        self._stop_event = stop_event
        self._send_lock = asyncio.Lock()
        self._in_flight: dict[str, asyncio.Task[None]] = {}

    async def send_json(self, payload: JsonObject) -> None:
        encoded = json.dumps(payload, ensure_ascii=False)
        async with self._send_lock:
            await self._ws.send(encoded)

    async def handshake(self, config: NodeConfig) -> None:
        hello = DeviceHello(
            type="hello",
            device_id=config.device_id,
            name=config.name,
            platform=current_platform(),
            connectors=["mac_commands"],
            kind="node",
        )
        await self.send_json(hello.model_dump(mode="json", exclude_none=True))
        raw = await asyncio.wait_for(self._ws.recv(), timeout=_READY_TIMEOUT_S)
        if not isinstance(raw, str):
            raise RuntimeError("Engine sent non-text frame during /device handshake.")
        frame = cast(JsonObject, json.loads(raw))
        if frame.get("type") != "ready":
            raise RuntimeError(f"Expected ready frame on /device, got {frame.get('type')!r}.")

    async def serve(self) -> None:
        loop = asyncio.get_running_loop()
        stopper: asyncio.Task[None] | None = None
        if self._stop_event is not None:
            stopper = asyncio.Task(self._close_on_stop(self._stop_event), loop=loop)
        try:
            async for raw in self._ws:
                if not isinstance(raw, str):
                    continue
                self._handle_frame(raw, loop)
        finally:
            if stopper is not None:
                stopper.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await stopper
            await self._cancel_all_in_flight()
            await self._dispatcher.close_all()

    async def _close_on_stop(self, stop_event: asyncio.Event) -> None:
        await stop_event.wait()
        with contextlib.suppress(Exception):
            await self._ws.close()

    def _handle_frame(self, raw: str, loop: asyncio.AbstractEventLoop) -> None:
        try:
            parsed: object = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(parsed, dict):
            return
        frame = cast(JsonObject, parsed)
        frame_type = frame.get("type")
        if frame_type == "cancel":
            ask_id = frame.get("id")
            if isinstance(ask_id, str) and (task := self._in_flight.pop(ask_id, None)) is not None:
                task.cancel()
            return
        if frame_type != "ask":
            return
        ask_id = frame.get("id")
        method = frame.get("method")
        params_raw = frame.get("params")
        if not isinstance(ask_id, str) or not isinstance(method, str):
            return
        params: JsonObject = cast(JsonObject, params_raw) if isinstance(params_raw, dict) else {}
        task = asyncio.Task(self._run_ask(ask_id, method, params), loop=loop)
        self._in_flight[ask_id] = task
        task.add_done_callback(lambda done, aid=ask_id: self._drop_task(aid, done))

    def _drop_task(self, ask_id: str, task: asyncio.Task[None]) -> None:
        if self._in_flight.get(ask_id) is task:
            self._in_flight.pop(ask_id, None)

    async def _run_ask(self, ask_id: str, method: str, params: JsonObject) -> None:
        try:
            result = await self._dispatcher.dispatch(method, params)
            reply: JsonObject = {"type": "answer", "id": ask_id, "result": result}
        except asyncio.CancelledError:
            raise
        except NodeRefusal as refusal:
            frame = DeviceRefusal(
                type="refusal", id=ask_id, code=refusal.code, message=refusal.message
            )
            reply = frame.model_dump(mode="json")
        except Exception as error:  # noqa: BLE001 - never crash the node loop on one ask
            frame = DeviceRefusal(type="refusal", id=ask_id, code="failed", message=str(error))
            reply = frame.model_dump(mode="json")

        with contextlib.suppress(ConnectionClosed, WebSocketException, OSError, RuntimeError):
            await self.send_json(reply)

    async def _cancel_all_in_flight(self) -> None:
        tasks = list(self._in_flight.values())
        self._in_flight.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


async def _sleep_backoff(seconds: float, stop_event: asyncio.Event | None) -> None:
    if stop_event is None:
        await asyncio.sleep(seconds)  # noqa: TID251 - standalone CLI node reconnect backoff
        return
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(stop_event.wait(), timeout=seconds)


async def _run_once(
    ws_url: str,
    config: NodeConfig,
    dispatcher: NodeDispatcher,
    stop_event: asyncio.Event | None,
) -> tuple[bool, bool]:
    """Run one `/device` connection. Returns `(reached_ready, should_stop)`."""
    headers = {"Authorization": f"Bearer {config.token}"}
    reached_ready = False
    try:
        async with connect(
            ws_url,
            additional_headers=headers,
            max_size=_MAX_WS_BYTES,
            open_timeout=15.0,
            close_timeout=5.0,
        ) as ws:
            runner = _SessionRunner(ws, dispatcher, stop_event)
            await runner.handshake(config)
            reached_ready = True
            logger.info("atlas node connected id=%s name=%s", config.device_id, config.name)
            await runner.serve()
            return reached_ready, False
    except InvalidStatus as error:
        status = error.response.status_code
        if status in (401, 403):
            logger.warning("atlas node rejected by engine (HTTP %d); stopping", status)
            return reached_ready, True
        logger.warning("atlas node handshake failed (HTTP %d)", status)
        return reached_ready, False
    except ConnectionClosed as closed:
        code = _close_code(closed)
        if code == _TOKEN_ENDED:
            logger.info("atlas node signed out (close 1008); stopping")
            return reached_ready, True
        logger.info("atlas node disconnected (code=%s)", code)
        return reached_ready, False
    except (OSError, WebSocketException, TimeoutError, RuntimeError) as error:
        logger.warning("atlas node connection error: %s", error)
        return reached_ready, False


async def run_node(
    config: NodeConfig,
    *,
    stop_event: asyncio.Event | None = None,
    wait: WaitFn | None = None,
    dispatcher: NodeDispatcher | None = None,
) -> int:
    """Connect to the Atlas engine `/device` line and serve coding asks until stopped.

    Returns `0` on clean exit (stop event, `--once` after ready, or 1008 sign-out) and `1` if
    `--once` failed before reaching `ready`.
    """
    ws_url = device_ws_url(config.server_url)
    active_dispatcher = dispatcher or NodeDispatcher(root=config.root)
    backoff = _INITIAL_BACKOFF_S

    while stop_event is None or not stop_event.is_set():
        reached_ready, should_stop = await _run_once(ws_url, config, active_dispatcher, stop_event)
        if should_stop:
            return 0
        if stop_event is not None and stop_event.is_set():
            return 0
        if config.once:
            return 0 if reached_ready else 1
        backoff = _INITIAL_BACKOFF_S if reached_ready else backoff
        if wait is not None:
            await wait(backoff)
        else:
            await _sleep_backoff(backoff, stop_event)
        backoff = min(backoff * 2.0, _MAX_BACKOFF_S)
    return 0


__all__: list[str] = ["NodeConfig", "WaitFn", "current_platform", "device_ws_url", "run_node"]
