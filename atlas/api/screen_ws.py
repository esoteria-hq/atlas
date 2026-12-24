"""WS /screen: the Screen, the user's cloud computer or Atlas's Chrome live, relayed to the
service's own Screen socket with the ticket `screen.open` gave, message by message as bytes."""

import asyncio
import contextlib

from fastapi import FastAPI, WebSocket
from starlette.websockets import WebSocketDisconnect

from atlas.api.auth import accept_with_bearer
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    ScreenClosed,
    ScreenLink,
)
from atlas.integrations.cloud_computer_config import resolve_cloud_computer

# Closed with this when the cloud computer won't open the Screen (no cloud computer, a bad or
# used ticket, not answering): the desktop asks for a new ticket and tries again.
SCREEN_UNAVAILABLE = 4503


def add_screen_routes(app: FastAPI, cloud_computer: CloudComputer | None) -> None:
    @app.websocket("/screen")
    async def screen(viewer: WebSocket) -> None:
        await accept_with_bearer(viewer)
        ticket = viewer.query_params.get("ticket", "")
        try:
            active = resolve_cloud_computer(cloud_computer)
            if active is None:
                raise CloudComputerError("This profile has no browser to show.")
            link = await active.open_screen(ticket)
        except CloudComputerError:
            with contextlib.suppress(WebSocketDisconnect, RuntimeError, OSError):
                await viewer.close(code=SCREEN_UNAVAILABLE)
            return
        await _pump(viewer, link)


async def _pump(viewer: WebSocket, link: ScreenLink) -> None:
    async def screen_to_viewer() -> None:
        while True:
            await viewer.send_bytes(await link.receive())

    async def viewer_to_screen() -> None:
        while True:
            message = await viewer.receive()
            if message["type"] == "websocket.disconnect":
                return
            await link.send(message.get("bytes") or (message.get("text") or "").encode())

    pumps = [asyncio.ensure_future(screen_to_viewer()), asyncio.ensure_future(viewer_to_screen())]
    try:
        await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for pump in pumps:
            pump.cancel()
        for pump in pumps:
            with contextlib.suppress(
                asyncio.CancelledError, ScreenClosed, WebSocketDisconnect, RuntimeError, OSError
            ):
                await pump
        await link.close()
        with contextlib.suppress(RuntimeError, WebSocketDisconnect, OSError):
            await viewer.close()
