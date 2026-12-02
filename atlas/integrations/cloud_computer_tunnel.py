"""The cloud computer's tunnel endpoint as the engine's relay reaches it: a Mac's route attached at
`/tunnel` with the cloud computer's key, without ever waking the machine
(docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md).

Attaching only connects: a cloud computer that is asleep doesn't answer, and nothing here asks
the machine broker to wake it. The tunnel's messages are binary frames this side never reads.
"""

import logging
from collections.abc import Awaitable, Callable
from typing import Protocol

import websockets
from websockets.asyncio.client import ClientConnection

from atlas import config, paths
from atlas.credential_values import remember

logger = logging.getLogger(__name__)

# A stopped machine's address answers nothing, so an attach gives up after this long.
_OPEN_WITHIN = 10.0


class TunnelUnavailable(Exception):
    """The cloud computer didn't take the tunnel: asleep, out of reach, or it refused."""


class TunnelClosed(Exception):
    """The tunnel to the cloud computer closed."""


class TunnelLink(Protocol):
    """One attached tunnel: whole messages both ways."""

    async def send(self, data: bytes) -> None:
        """TunnelClosed once the tunnel is closed."""
        ...

    async def receive(self) -> bytes:
        """The next message the cloud computer sent; TunnelClosed once the tunnel is closed."""
        ...

    async def close(self) -> None: ...


type TunnelOpener = Callable[[], Awaitable[TunnelLink]]
"""Attaches a tunnel; TunnelUnavailable when the cloud computer doesn't take it now."""


class WebSocketTunnel:
    """The tunnel over the cloud computer's `/tunnel` WebSocket."""

    def __init__(self, connection: ClientConnection) -> None:
        self._connection = connection

    @staticmethod
    def opener(address: str, key: str) -> TunnelOpener:
        remember(key)
        url = "ws" + address.removeprefix("http") + "/tunnel"

        async def attach() -> TunnelLink:
            try:
                connection = await websockets.connect(
                    url,
                    additional_headers={"Authorization": f"Bearer {key}"},
                    max_size=None,
                    open_timeout=_OPEN_WITHIN,
                )
            except (OSError, TimeoutError, websockets.InvalidHandshake) as error:
                raise TunnelUnavailable(str(error)) from error
            return WebSocketTunnel(connection)

        return attach

    async def send(self, data: bytes) -> None:
        try:
            await self._connection.send(data)
        except websockets.ConnectionClosed as closed:
            raise TunnelClosed from closed

    async def receive(self) -> bytes:
        try:
            message = await self._connection.recv()
        except websockets.ConnectionClosed as closed:
            raise TunnelClosed from closed
        return message if isinstance(message, bytes) else message.encode()

    async def close(self) -> None:
        await self._connection.close()


def tunnel_from_config() -> TunnelOpener | None:
    """The tunnel opener for the cloud computer config.yaml names, with the key in the profile's
    credentials; None without both."""
    address = config.cloud_computer_address()
    key_file = paths.cloud_computer_key()
    if address is None or not key_file.is_file():
        return None
    return WebSocketTunnel.opener(address, key_file.read_text().strip())
