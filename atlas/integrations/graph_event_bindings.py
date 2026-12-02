"""Protected exact-resource Microsoft observation bindings, never selected by callback content."""

import json
import re
from dataclasses import asdict, dataclass
from typing import Literal
from urllib.parse import urlsplit

from atlas import paths
from atlas.integrations.tokens import write_private

type GraphProduct = Literal["mail", "calendar", "drive", "teams", "transcripts"]
_ROUTE = re.compile(r"[0-9a-f]{32}")
# The user's own OneDrive as Graph takes its subscription from personal and work accounts alike
# (`drives/<id>/root` only from work ones); reads keep `drives/<id>`.
ONE_DRIVE = "me/drive/root"
_RESOURCES = {
    "mail": re.compile(r"me/messages"),
    "calendar": re.compile(r"me/events"),
    "drive": re.compile(r"drives/[^/?#]+/root"),
    "teams": re.compile(r"(?:chats/[^/?#]+|teams/[^/?#]+/channels/[^/?#]+)/messages"),
    "transcripts": re.compile(
        r"(?:me/onlineMeetings/[^/?#]+/transcripts|users/[^/?#]+/onlineMeetings/getAllTranscripts)"
    ),
}
_COLLECTIONS = ("me", "users", "messages", "events", "drives", "drive", "root", "chats", "teams")
_NAMES = {
    name.lower(): name
    for name in (*_COLLECTIONS, "channels", "onlineMeetings", "transcripts", "replies")
}
_KEYED = set(_NAMES) - {"me", "root", "drive"}


@dataclass(frozen=True)
class Binding:
    connection_id: str
    resource: str
    product: GraphProduct
    client_state: str
    subscription_id: str
    revision: int
    notification_url: str
    expires_at: float
    tenant_id: str = ""
    user_id: str = ""
    # The user's own OneDrive, which Atlas set up itself: Graph watches it as `ONE_DRIVE`. A
    # drive an admin chose by id is watched, and its notices taken, by that id only.
    own_drive: bool = False


def validate(binding: Binding) -> None:
    parsed = urlsplit(binding.notification_url)
    if (
        binding.product not in _RESOURCES
        or type(binding.own_drive) is not bool
        or binding.own_drive
        and binding.product != "drive"
        or not _RESOURCES[binding.product].fullmatch(binding.resource)
        or not binding.connection_id
        or type(binding.revision) is not int
        or binding.revision < 1
        or len(binding.client_state) < 32
        or len(binding.client_state) > 128
        or parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
        or parsed.query
        or not re.fullmatch(r"/events/graph/[0-9a-f]{32}", parsed.path)
    ):
        raise ValueError("Give a current account, exact supported resource and protected callback.")


def load(route: str) -> Binding | None:
    if not _ROUTE.fullmatch(route):
        return None
    try:
        binding = Binding(**json.loads(_path(route).read_text()))
        validate(binding)
        return binding
    except (OSError, ValueError, TypeError, KeyError):
        return None


def save(route: str, binding: Binding) -> None:
    if not _ROUTE.fullmatch(route):
        raise ValueError("Give a random callback route.")
    validate(binding)
    write_private(_path(route), asdict(binding))


def for_connection(connection_id: str) -> list[tuple[str, Binding]]:
    return [
        (route, bound)
        for path in paths.credentials_dir().glob("graph-event-*.json")
        if (route := path.stem.removeprefix("graph-event-"))
        and (bound := load(route))
        and bound.connection_id == connection_id
    ]


def remove_connection(connection_id: str) -> None:
    for route, _binding in for_connection(connection_id):
        _path(route).unlink(missing_ok=True)


def _path(route: str):
    return paths.credentials_dir() / ("graph-event-" + route + ".json")


def transcript_push(bound: Binding) -> bool:
    """The connected user's organized-meeting stream; exact meeting bindings remain readable."""
    return bound.product == "transcripts" and bound.resource.endswith("/getAllTranscripts")


def canonical_resource(bound: Binding, resource: str, tenant_id: str = "") -> str | None:
    """Only the subscribed user's provider identity can become a /me read.

    Graph names collections in any casing (`Users/<id>/Messages/<id>`); ids stay exact. A
    `users/<id>@<tenant>` form must name the notification's tenant and any stored one.
    """
    candidate = odata_resource(resource)
    if candidate is None:
        return None
    parts = candidate.split("/")
    parts = [
        part if index and parts[index - 1].lower() in _KEYED else _NAMES.get(part.lower(), part)
        for index, part in enumerate(parts)
    ]
    if parts[0] == "users":
        user, at, tenant = parts[1].partition("@") if len(parts) > 2 else ("", "", "")
        tenants = {known for known in (tenant_id, bound.tenant_id) if known}
        if not bound.user_id or user != bound.user_id or at and tenants != {tenant}:
            return None
        parts = ["me", *parts[2:]]
    candidate = "/".join(parts)
    if transcript_push(bound):
        return (
            candidate
            if re.fullmatch(r"me/onlineMeetings/[^/]+/transcripts/[^/]+", candidate)
            else None
        )
    if bound.product == "drive" and (
        candidate == bound.resource or bound.own_drive and candidate == ONE_DRIVE
    ):
        return bound.resource
    if candidate.startswith(bound.resource + "/"):
        suffix = candidate[len(bound.resource) + 1 :]
        parts = suffix.split("/")
        reply = (
            bound.product == "teams"
            and bound.resource.startswith("teams/")
            and (len(parts) == 3 and parts[1] == "replies")
        )
        if (len(parts) == 1 or reply) and all(
            part and part not in {".", ".."} and "?" not in part and "#" not in part
            for part in parts
        ):
            return bound.resource + "/" + suffix
    return None


def same_scope(left: Binding | None, right: Binding) -> bool:
    """Subscription renewal changes delivery metadata, never the accepted source authority."""
    if left is None:
        return False
    return (
        left.connection_id,
        left.resource,
        left.product,
        left.client_state,
        left.revision,
        left.notification_url,
        left.tenant_id,
        left.user_id,
        left.own_drive,
    ) == (
        right.connection_id,
        right.resource,
        right.product,
        right.client_state,
        right.revision,
        right.notification_url,
        right.tenant_id,
        right.user_id,
        right.own_drive,
    )


def odata_resource(resource: str) -> str | None:
    """Normalize Graph's documented entity-key form without accepting another ownership path."""
    from urllib.parse import unquote

    normalized: list[str] = []
    for part in resource.strip("/").split("/"):
        key = re.fullmatch(r"([A-Za-z]+)\('((?:[^']|'')+)'\)", part)
        values = [key[1].lower(), key[2].replace("''", "'")] if key else [part]
        for value in values:
            decoded = unquote(value)
            if not decoded or decoded in {".", ".."} or any(char in decoded for char in "/?#"):
                return None
            normalized.append(decoded)
    return "/".join(normalized)
