"""A message the user sends runs once: the desktop names each one (`client_message_id`), the same
name sent again answers as it first did, and `prompt.status` says whether one landed."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.sessions import (
    PromptStatusParams,
    PromptStatusResult,
    PromptSubmitParams,
    PromptSubmitResult,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.store import sent_messages
from atlas.store import sessions as stored

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

type _Sent = tuple[str, str]


class Landing:
    """The messages this process is taking in now: each until its submit ends and, for a
    correction, until its run takes or refuses it, even after its submit's client left."""

    def __init__(self) -> None:
        self._going: dict[_Sent, set[asyncio.Future[Any]]] = {}

    def hold(self, sent: _Sent, outcome: asyncio.Future[Any]) -> None:
        """The message isn't settled until `outcome` is done."""
        holders = self._going.setdefault(sent, set())
        holders.add(outcome)

        def done(_: asyncio.Future[Any]) -> None:
            holders.discard(outcome)
            if not holders and self._going.get(sent) is holders:
                del self._going[sent]

        outcome.add_done_callback(done)

    @contextmanager
    def holding(self, sent: _Sent) -> Generator[None]:
        """The message isn't settled while the block runs."""
        submit: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self.hold(sent, submit)
        try:
            yield
        finally:
            submit.set_result(None)

    async def settled(self, sent: _Sent) -> None:
        """Wait until nothing in this process is taking the message in."""
        while holders := self._going.get(sent):
            await asyncio.wait(list(holders))


type _Submit = Callable[[RpcConnection, PromptSubmitParams], Awaitable[PromptSubmitResult]]


async def submit_once(
    connection: RpcConnection, params: PromptSubmitParams, submit: _Submit
) -> PromptSubmitResult:
    """`submit` the message, unless it already landed under its `client_message_id`: then the
    answer is the first one and nothing runs. A repeat sent while the first is still being taken
    in waits for it."""
    if params.client_message_id is None:
        return await submit(connection, params)
    sent = (params.session_id, params.client_message_id)
    landing = connection.sessions.landing
    await landing.settled(sent)
    if first := sent_messages.find(connection.database, *sent):
        return PromptSubmitResult(status=first.status, message_id=first.message_id)
    with landing.holding(sent):
        return await submit(connection, params)


async def status(connection: RpcConnection, params: PromptStatusParams) -> PromptStatusResult:
    """prompt.status: whether the message landed, once it has or never will."""
    found = stored.find_session(connection.database, params.session_id)
    if found is not None and found.source != "chat":
        raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, f"No session {params.session_id!r}.")
    sent = (params.session_id, params.client_message_id)
    await connection.sessions.landing.settled(sent)
    landed = sent_messages.find(connection.database, *sent)
    return PromptStatusResult(
        received=landed is not None, message_id=landed.message_id if landed else None
    )


SENT_ONCE_ANSWERS = (
    rpc(
        "prompt.status",
        status,
        (
            "After a dropped connection: did the message sent under this client_message_id"
            " land? Answered once it has landed or never will (a correction still waiting for"
            " its run is waited for); a session the engine never stored has received nothing."
        ),
    ),
)
