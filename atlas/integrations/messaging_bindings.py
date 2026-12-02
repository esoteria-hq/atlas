"""Private callback routes bind signed message events to one connected account generation."""

import json
import re
from dataclasses import asdict, dataclass
from typing import cast

from atlas import paths
from atlas.integrations.tokens import write_private

_ID = re.compile(r"[0-9a-f]{32}")


@dataclass(frozen=True)
class Binding:
    connection_id: str
    provider: str
    route: str
    callback_url: str | None
    revision: float


def save(binding: Binding) -> None:
    """Replace a connection's callback generation; its old route immediately stops resolving."""
    if not _ID.fullmatch(binding.connection_id) or not _ID.fullmatch(binding.route):
        raise ValueError("A callback needs an opaque account and route.")
    write_private(_path(binding.connection_id), asdict(binding))


def for_connection(connection_id: str) -> Binding | None:
    if not _ID.fullmatch(connection_id):
        return None
    try:
        raw: object = json.loads(_path(connection_id).read_text())
        if not isinstance(raw, dict):
            return None
        data = cast(dict[str, object], raw)
        if data.get("connection_id") != connection_id or data.get("provider") not in {
            "twilio",
            "whatsapp_business",
        }:
            return None
        route = data.get("route")
        url = data.get("callback_url")
        revision = data.get("revision")
        if (
            not isinstance(route, str)
            or not _ID.fullmatch(route)
            or not isinstance(revision, (int, float))
            or isinstance(revision, bool)
        ):
            return None
        if url is not None and not isinstance(url, str):
            return None
        return Binding(connection_id, str(data["provider"]), route, url, float(revision))
    except (OSError, ValueError, TypeError):
        return None


def for_route(provider: str, route: str) -> Binding | None:
    if not _ID.fullmatch(route):
        return None
    matches = [
        binding
        for file in paths.credentials_dir().glob("message-event-*.json")
        if (binding := for_connection(file.stem.removeprefix("message-event-")))
        and binding.route == route
        and binding.provider == provider
    ]
    return matches[0] if len(matches) == 1 else None


def remove(connection_id: str) -> None:
    if _ID.fullmatch(connection_id):
        _path(connection_id).unlink(missing_ok=True)


def _path(connection_id: str):
    return paths.credentials_dir() / ("message-event-" + connection_id + ".json")
