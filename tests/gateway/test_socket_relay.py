"""A relayed socket cancelled by its server stops both of its pumps, and ends with the server's own
cancellation, which the server tells apart from any other."""

import asyncio
from typing import Any, cast

import pytest
from starlette.websockets import WebSocket, WebSocketState
from websockets.asyncio.client import ClientConnection

from atlas.gateway.socket_relay import (
    _pump,  # pyright: ignore[reportPrivateUsage] - the test drives the relay's pump alone
)

pytestmark = pytest.mark.anyio


class User:
    """The user's side: it closes at once, or sends nothing until `waiting` is done."""

    def __init__(self, waiting: asyncio.Future[None], *, closes: bool = False) -> None:
        self.waiting = waiting
        self.closes = closes
        self.client_state = self.application_state = WebSocketState.CONNECTED

    async def receive(self) -> dict[str, Any]:
        if self.closes:
            return {"type": "websocket.disconnect", "code": 1000}
        await self.waiting
        raise AssertionError("the user's side never sends")


class Profile:
    """The profile's side: it sends nothing until `waiting` is done."""

    close_code = None
    close_reason = None

    def __init__(self, waiting: asyncio.Future[None]) -> None:
        self.waiting = waiting

    def __aiter__(self) -> "Profile":
        return self

    async def __anext__(self) -> str:
        await self.waiting
        raise AssertionError("the profile's side never sends")

    async def close(self, code: int = 1000) -> None:
        pass


def pumping(user: User, profile: Profile) -> "asyncio.Task[None]":
    return asyncio.create_task(
        _pump(cast(WebSocket, user), cast(ClientConnection, profile), watch=None)
    )


async def test_a_socket_cancelled_while_relaying_stops_both_pumps() -> None:
    loop = asyncio.get_running_loop()
    rep_side, profile_side = loop.create_future(), loop.create_future()
    relaying = pumping(User(rep_side), Profile(profile_side))
    await asyncio.sleep(0)

    relaying.cancel()
    with pytest.raises(asyncio.CancelledError):
        await relaying

    assert rep_side.cancelled() and profile_side.cancelled()


async def test_a_socket_cancelled_as_its_pumps_stop_ends_with_that_cancellation() -> None:
    profile_side = asyncio.get_running_loop().create_future()
    relaying = pumping(
        User(asyncio.get_running_loop().create_future(), closes=True), Profile(profile_side)
    )
    # Cancelled the instant the user's close stops the other pump, before that pump runs again.
    profile_side.add_done_callback(lambda _: relaying.cancel("the server's"))

    with pytest.raises(asyncio.CancelledError) as cancelled:
        await relaying

    assert cancelled.value.args == ("the server's",)
