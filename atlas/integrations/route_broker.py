"""The server's route broker as a profile reaches it: route this profile's own change notices.

The broker (`atlas.routes`, a root service) knows the calling profile from the kernel, so a
request names only the connection, the route and, for a shared door, the sign-in the broker
shows the vendor to confirm the account. Off the server (a Mac in development, CI) there is no
broker: nothing is routed, and the app tells nobody anything instantly.
"""

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from atlas import paths

_ANSWER_WITHIN = 30.0


class NotRouted(Exception):
    """The broker refused or couldn't be reached; the message says why, in words for the user."""


class HeldElsewhere(NotRouted):
    """The broker refused because another of the server's profiles holds the account."""


@dataclass(frozen=True)
class GmailRoute:
    mailbox: str
    callback_url: str
    topic: str
    service_account: str


@dataclass(frozen=True)
class SlackRoute:
    route: str
    workspace_id: str
    user_id: str
    channel_ids: tuple[str, ...]


@dataclass(frozen=True)
class LinearRoute:
    organization_id: str
    user_id: str


@dataclass(frozen=True)
class GitHubRoute:
    """The GitHub App's installations the sign-in reaches, and whose sign-in it is."""

    installation_ids: tuple[str, ...]
    user_id: str


class RouteBroker:
    def __init__(self, socket: Path = paths.ROUTE_BROKER_SOCKET) -> None:
        self._socket = socket

    def present(self) -> bool:
        """Whether this profile runs on a server with a route broker."""
        return self._socket.exists()

    async def route(self, provider: str, route: str, connection_id: str) -> str:
        """The public callback address of this profile's own `route`."""
        answer = await self._ask(
            {"op": "route", "provider": provider, "route": route, "connection_id": connection_id}
        )
        return str(answer["callback_url"])

    async def gmail(self, route: str, connection_id: str, token: str) -> GmailRoute:
        answer = await self._ask(
            {"op": "gmail", "route": route, "connection_id": connection_id, "token": token}
        )
        return GmailRoute(
            str(answer["mailbox"]),
            str(answer["callback_url"]),
            str(answer["topic"]),
            str(answer["service_account"]),
        )

    async def slack(self, connection_id: str, token: str) -> SlackRoute:
        answer = await self._ask({"op": "slack", "connection_id": connection_id, "token": token})
        return SlackRoute(
            str(answer["route"]),
            str(answer["workspace_id"]),
            str(answer["user_id"]),
            tuple(str(c) for c in cast(list[Any], answer["channel_ids"])),
        )

    async def linear(self, route: str, connection_id: str, token: str) -> LinearRoute:
        answer = await self._ask(
            {"op": "linear", "route": route, "connection_id": connection_id, "token": token}
        )
        return LinearRoute(str(answer["organization_id"]), str(answer["user_id"]))

    async def github(self, route: str, connection_id: str, token: str) -> GitHubRoute:
        answer = await self._ask(
            {"op": "github", "route": route, "connection_id": connection_id, "token": token}
        )
        return GitHubRoute(
            tuple(str(i) for i in cast(list[Any], answer["installation_ids"])),
            str(answer["user_id"]),
        )

    async def model_relay(self) -> str:
        """The public base address of this profile's model relay, which its coding jobs' model
        calls reach through the gateway (`atlas.model_relay_route`)."""
        answer = await self._ask({"op": "model_relay"})
        return str(answer["base_url"])

    async def forget(self, connection_id: str) -> None:
        """Every route of a connection the user disconnected."""
        await self._ask({"op": "forget", "connection_id": connection_id})

    async def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        try:
            answer = await asyncio.wait_for(self._exchange(request), _ANSWER_WITHIN)
        except (OSError, TimeoutError, ValueError) as error:
            raise NotRouted("The server's route broker didn't answer.") from error
        if "error" in answer:
            refused = HeldElsewhere if answer.get("held_elsewhere") else NotRouted
            raise refused(str(answer["error"]))
        return answer

    async def _exchange(self, request: dict[str, Any]) -> dict[str, Any]:
        reader, writer = await asyncio.open_unix_connection(self._socket)
        try:
            writer.write(json.dumps(request).encode() + b"\n")
            await writer.drain()
            answer: object = json.loads(await reader.readline())
        finally:
            writer.close()
        if not isinstance(answer, dict):
            raise ValueError("the route broker's answer isn't an object")
        return cast(dict[str, Any], answer)
