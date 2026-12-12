"""The route broker's server settings: the public address and the shared doors an admin set up
once (`/etc/atlas/routes.json`, root's), read afresh for every request."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from atlas import paths
from atlas.source_event_route import ROUTE


@dataclass(frozen=True)
class GmailDoor:
    """The one Pub/Sub push subscription every mailbox's notices arrive at: its route, the topic
    each mailbox watches into, and the service account whose token the push carries."""

    route: str
    topic: str
    service_account: str


def _empty_doors() -> Mapping[str, str]:
    return {}


@dataclass(frozen=True)
class RouteSettings:
    public_url: str | None = None
    gmail: GmailDoor | None = None
    doors: Mapping[str, str] = field(default_factory=_empty_doors)

    @property
    def slack_route(self) -> str | None:
        return self.doors.get("slack")

    @property
    def linear_route(self) -> str | None:
        return self.doors.get("linear")

    @property
    def github_route(self) -> str | None:
        return self.doors.get("github")


def load(
    settings: Path = paths.ROUTE_SETTINGS, server_url: Path = paths.SERVER_URL
) -> RouteSettings:
    """What's set up now; a missing or malformed piece is simply not set up."""
    try:
        public_url: str | None = server_url.read_text().strip().rstrip("/") or None
    except OSError:
        public_url = None
    try:
        raw: object = json.loads(settings.read_text())
        document = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        document = {}
    doors = {
        name: route
        for name in ("slack", "linear", "github")
        if (route := _route(document, name)) is not None
    }
    return RouteSettings(public_url, _gmail(document.get("gmail")), doors)


def _gmail(raw: object) -> GmailDoor | None:
    if not isinstance(raw, dict):
        return None
    door = cast(dict[str, Any], raw)
    route, topic, account = door.get("route"), door.get("topic"), door.get("service_account")
    if (
        isinstance(route, str)
        and ROUTE.fullmatch(route)
        and isinstance(topic, str)
        and topic.startswith("projects/")
        and "/topics/" in topic
        and isinstance(account, str)
        and account.endswith(".gserviceaccount.com")
    ):
        return GmailDoor(route, topic, account)
    return None


def _route(document: dict[str, Any], door: str) -> str | None:
    raw = document.get(door)
    route = cast(dict[str, Any], raw).get("route") if isinstance(raw, dict) else None
    return route if isinstance(route, str) and ROUTE.fullmatch(route) else None
