"""Authenticated Screen WebSocket transport, and who holds the Screen's mouse and keyboard."""

import asyncio
from collections import Counter
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, cast
from urllib.parse import quote

import httpx
import websockets
from websockets.asyncio.client import ClientConnection

from atlas.integrations.cloud_computer_answers import CloudComputerError
from atlas.integrations.cloud_computer_types import (
    HeldBy,
    Holder,
    ScreenClosed,
    ScreenLink,
    ScreenOpener,
)

# The cloud computer's words for who holds it (`ControlState.holder`), in the user's.
_HELD_BY: dict[str, HeldBy] = {"atlas": "atlas", "rep": "user"}  # allow-word: rep - its word


def holder_of(control: dict[str, Any]) -> Holder | None:
    """Who holds the cloud computer, from its control state (`ControlState`: a Take over's or
    Hand back's answer, or `/screen/control`'s); None when it names no holder or epoch."""
    word, epoch = control.get("holder"), control.get("epoch")
    held_by = _HELD_BY.get(word) if isinstance(word, str) else None
    if held_by is None or not isinstance(epoch, int):
        return None
    return Holder(held_by, epoch, shown=control.get("shown") is True)


def control_body(
    task_id: str | None, *, active_tab_id: str | None = None, **flags: bool
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "task_id": task_id,
        **{name: True for name, on in flags.items() if on},
    }
    if active_tab_id:
        body["active_tab_id"] = active_tab_id
    return body


def moved_holder(control: dict[str, Any]) -> Holder:
    """Who holds the cloud computer, from its answer to a Take over or Hand back; CloudComputerError
    when it names none."""
    holder = holder_of(control)
    if holder is None:
        raise CloudComputerError("The cloud computer didn't say who holds its mouse and keyboard.")
    return holder


async def screen_holder(http: httpx.AsyncClient, task_id: str | None) -> Holder | None:
    """Who holds `task_id`'s Screen, as the awake cloud computer says (`/screen/control`); None
    when it doesn't answer within moments. Never wakes it or raises."""
    try:
        response = await http.get(
            "/screen/control", params={"task_id": task_id} if task_id else None, timeout=5
        )
        answer: object = response.json() if response.is_success else None
    except (httpx.HTTPError, ValueError):
        return None
    return holder_of(cast(dict[str, Any], answer)) if isinstance(answer, dict) else None


LOST_ANSWER_LOOKS_APART = (0.0, 1.0, 2.0, 3.0)


async def user_holds(
    http: httpx.AsyncClient, task_id: str | None, wait: Callable[[float], Awaitable[None]]
) -> bool:
    """Whether the service says the user holds `task_id`'s browser, asked a few times apart: a
    Take over whose answer was lost may still be moving it."""
    for apart in LOST_ANSWER_LOOKS_APART:
        await wait(apart)
        held = await screen_holder(http, task_id)
        if held is not None and held.held_by == "user":
            return True
    return False


class HolderReads:
    """Who holds a Screen, asked of the cloud computer (`screen_holder`) without anyone waiting on
    the answer: opening the Screen hands its ticket back at once, and `learnt` hears the holder
    (session id, task id, holder) once the cloud computer says it."""

    def __init__(
        self, http: httpx.AsyncClient, learnt: Callable[[str, str | None, Holder], None]
    ) -> None:
        self._http = http
        self._learnt = learnt
        self._asking: set[asyncio.Task[None]] = set()

    def ask(self, session_id: str, task_id: str | None) -> None:
        async def asked() -> None:
            if (held := await screen_holder(self._http, task_id)) is not None:
                self._learnt(session_id, task_id, held)

        asking = asyncio.create_task(asked())
        self._asking.add(asking)
        asking.add_done_callback(self._asking.discard)

    async def aclose(self) -> None:
        for asking in self._asking:
            asking.cancel()
        await asyncio.gather(*self._asking, return_exceptions=True)


async def passive_ticket(http: httpx.AsyncClient, task_id: str | None) -> httpx.Response:
    """Read a Screen ticket without waking or retrying an unavailable cloud computer."""
    try:
        return await http.post(
            "/screen/ticket", json={"wake": False, "task_id": task_id}, timeout=5.0
        )
    except httpx.HTTPError as error:
        raise CloudComputerError(
            "The screen is unavailable while the cloud computer is asleep or disconnected. "
            "Atlas wakes it when work needs it."
        ) from error


class WebSocketScreen:
    """The Screen over the cloud computer's `/screen` WebSocket, with its key and a ticket."""

    def __init__(self, connection: ClientConnection) -> None:
        self._connection = connection

    @staticmethod
    def opener(address: str, key: str) -> ScreenOpener:
        base = "ws" + address.removeprefix("http")

        async def open_with(ticket: str) -> ScreenLink:
            connection = await websockets.connect(
                f"{base}/screen?ticket={quote(ticket, safe='')}",
                additional_headers={"Authorization": f"Bearer {key}"},
                max_size=None,
                open_timeout=10,
                compression=None,
            )
            return WebSocketScreen(connection)

        return open_with

    async def send(self, data: bytes) -> None:
        try:
            await self._connection.send(data)
        except websockets.ConnectionClosed as closed:
            raise ScreenClosed from closed

    async def receive(self) -> bytes:
        try:
            message = await self._connection.recv()
        except websockets.ConnectionClosed as closed:
            raise ScreenClosed from closed
        return message if isinstance(message, bytes) else message.encode()

    async def close(self) -> None:
        await self._connection.close()


class Presses:
    def __init__(self) -> None:
        self._started = 0
        self._under_way: Counter[str | None] = Counter()

    @asynccontextmanager
    async def pressing(self, session_id: str | None) -> AsyncGenerator[None]:
        self._started += 1
        self._under_way[session_id] += 1
        try:
            yield
        finally:
            self._under_way[session_id] -= 1
            if not self._under_way[session_id]:
                del self._under_way[session_id]

    def stamp(self, session_id: str | None) -> int | None:
        return None if session_id in self._under_way else self._started

    def none_since(self, stamp: int | None, session_id: str | None) -> bool:
        return stamp == self._started and session_id not in self._under_way
