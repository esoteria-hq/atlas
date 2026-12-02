"""Private channel tokens authenticate Calendar and Drive resource notifications."""

import json
from dataclasses import asdict, dataclass

import httpx

from atlas import paths
from atlas.integrations.google_observation import CALENDAR, DRIVE, request
from atlas.integrations.tokens import write_private
from atlas.source_event_route import ROUTE


@dataclass(frozen=True)
class Channel:
    id: str
    route: str
    resource: str
    resource_id: str
    token: str
    expires_at: float
    connection_id: str
    binding_revision: int


def save(channel: Channel) -> None:
    if not ROUTE.fullmatch(channel.id) or not ROUTE.fullmatch(channel.route) or not channel.token:
        raise ValueError("Select protected channel and routing identities.")
    write_private(_path(channel.id), asdict(channel))


def load(channel_id: str) -> Channel | None:
    if not ROUTE.fullmatch(channel_id):
        return None
    try:
        return Channel(**json.loads(_path(channel_id).read_text()))
    except (OSError, ValueError, TypeError):
        return None


def for_route(route: str) -> list[Channel]:
    return [
        channel
        for file in paths.credentials_dir().glob("google-channel-*.json")
        if (channel := load(file.stem.removeprefix("google-channel-"))) and channel.route == route
    ]


async def stop(http: httpx.AsyncClient, token: str, product: str, channel: Channel) -> None:
    """Ask Google to stop notifying a superseded channel. Raises ProviderError."""
    base = CALENDAR if product == "calendar" else DRIVE
    await request(
        http,
        token,
        "POST",
        base + "/channels/stop",
        body={"id": channel.id, "resourceId": channel.resource_id},
    )


def remove(channel_id: str) -> None:
    _path(channel_id).unlink(missing_ok=True)


def _path(channel_id: str):
    return paths.credentials_dir() / ("google-channel-" + channel_id + ".json")
