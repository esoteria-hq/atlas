"""Protected Slack bindings select a workspace and conversations independently of payload content:
the rep's DMs and the channels they're in, as the route broker listed them when they connected.

The gateway's one app-wide route serves every workspace, so a Profile keeps one binding per route
and Slack account, named by its key `<route>-<connection id>`.
"""

import json
import re
from dataclasses import asdict, dataclass, replace
from typing import Any, cast

from atlas import paths
from atlas.integrations.slack_web import is_channel_id
from atlas.integrations.tokens import write_private
from atlas.source_event_route import ROUTE

_KEY = re.compile(ROUTE.pattern + r"-[0-9a-f]{32}")
# The most conversations one binding lists (the rep's DMs and the channels they're in).
MOST_CHANNELS = 2000


@dataclass(frozen=True)
class Binding:
    connection_id: str
    workspace_id: str
    channel_ids: tuple[str, ...]
    revision: int
    secret: str
    # The user's own Slack member id: Slack's `authorizations` naming it admit an event in a
    # conversation the list doesn't hold yet. Empty in bindings saved before it was kept.
    user_id: str = ""


_FIELDS = {"connection_id", "workspace_id", "channel_ids", "revision", "secret"}


def binding_key(route: str, connection_id: str) -> str:
    return route + "-" + connection_id


def save(route: str, binding: Binding) -> str:
    """Bind `route` for the binding's account; returns the binding's key."""
    if not ROUTE.fullmatch(route):
        raise ValueError("Select a random 32-character hexadecimal callback route.")
    validate(binding)
    bound = binding_key(route, binding.connection_id)
    if not _KEY.fullmatch(bound):
        raise ValueError("Select this Profile's current Slack connection.")
    write_private(_path(bound), asdict(binding))
    return bound


def validate(binding: Binding) -> None:
    if (
        not binding.connection_id
        or not binding.workspace_id
        or binding.revision < 1
        or len(binding.secret) < 16
        or len(binding.channel_ids) > MOST_CHANNELS
        or any(not is_channel_id(channel) for channel in binding.channel_ids)
    ):
        raise ValueError(
            "Select a current workspace, bounded channels, revision and signing secret."
        )


def load(bound: str) -> Binding | None:
    if not _KEY.fullmatch(bound):
        return None
    try:
        raw: object = json.loads(_path(bound).read_text())
        if not isinstance(raw, dict):
            return None
        value = cast(dict[str, Any], raw)
        if set(value) not in (_FIELDS, _FIELDS | {"user_id"}):
            return None
        if any(
            not isinstance(value.get(key, ""), str)
            for key in ("connection_id", "workspace_id", "secret", "user_id")
        ):
            return None
        channels: Any = value["channel_ids"]
        if not isinstance(channels, list) or any(
            not isinstance(item, str) for item in cast(list[object], channels)
        ):
            return None
        if type(value["revision"]) is not int:
            return None
        binding = Binding(
            value["connection_id"],
            value["workspace_id"],
            tuple(cast(list[str], channels)),
            value["revision"],
            value["secret"],
            value.get("user_id", ""),
        )
        validate(binding)
        return binding if bound == binding_key(bound[:32], binding.connection_id) else None
    except (OSError, ValueError, TypeError, KeyError):
        return None


def keep_channel(bound: str, binding: Binding, channel: str) -> Binding:
    """The saved binding with a conversation Slack said is the user's, kept until the next
    listing replaces it (a DM stays: `instant_slack.refresh`). Widens the binding as saved now,
    never `binding`, which a refresh may have replaced meanwhile; a full list or a malformed id
    leaves it as it is."""
    current = load(bound) or binding
    if (
        channel in current.channel_ids
        or len(current.channel_ids) >= MOST_CHANNELS
        or not is_channel_id(channel)
    ):
        return current
    widened = replace(current, channel_ids=(*current.channel_ids, channel))
    save(bound[:32], widened)
    return widened


def for_connection(connection_id: str) -> list[tuple[str, Binding]]:
    return [(bound, binding) for bound, binding in _all() if binding.connection_id == connection_id]


def at_route(route: str) -> list[tuple[str, Binding]]:
    return [(bound, binding) for bound, binding in _all() if bound[:32] == route]


def remove_connection(connection_id: str) -> None:
    for bound, _binding in for_connection(connection_id):
        _path(bound).unlink(missing_ok=True)


def _all() -> list[tuple[str, Binding]]:
    return [
        (bound, binding)
        for path in paths.credentials_dir().glob("slack-event-*.json")
        if (binding := load(bound := path.stem.removeprefix("slack-event-")))
    ]


def _path(bound: str):
    return paths.credentials_dir() / ("slack-event-" + bound + ".json")
