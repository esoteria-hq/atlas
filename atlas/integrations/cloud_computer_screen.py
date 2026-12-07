"""Authenticated Screen WebSocket transport, and who holds the Screen's mouse and keyboard."""

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any, cast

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
    return Holder(held_by, epoch) if held_by is not None and isinstance(epoch, int) else None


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
                f"{base}/screen?ticket={ticket}",
                additional_headers={"Authorization": f"Bearer {key}"},
                max_size=None,
                open_timeout=10,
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
    """The user's Take overs and Hand backs, counted as they start and while they run, so a look
    at who holds a browser can tell a read taken before their latest press from one after."""

    def __init__(self) -> None:
        self.started = 0
        self._under_way: Counter[str | None] = Counter()

    @asynccontextmanager
    async def pressing(self, session_id: str | None) -> AsyncIterator[None]:
        self.started += 1
        self._under_way[session_id] += 1
        try:
            yield
        finally:
            self._under_way[session_id] -= 1
            if not self._under_way[session_id]:
                del self._under_way[session_id]

    def none_since(self, started: int, session_id: str | None) -> bool:
        """Whether no press started since `started` was read and none of `session_id`'s runs."""
        return self.started == started and session_id not in self._under_way
