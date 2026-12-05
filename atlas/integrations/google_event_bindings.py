"""Protected Google event bindings select accounts, products and bounded resources."""

import json
from dataclasses import asdict, dataclass
from typing import Literal, cast
from urllib.parse import urlsplit

from atlas import paths
from atlas.integrations.tokens import write_private
from atlas.source_event_route import ROUTE

type Product = Literal["gmail", "calendar", "drive", "chat", "meet"]
# A Drive binding's resource for every change in the user's Drive (files they own or that are
# shared with them), rather than one file.
WHOLE_DRIVE = "my-drive"


@dataclass(frozen=True)
class Binding:
    connection_id: str
    product: Product
    resources: tuple[str, ...]
    revision: int
    callback_url: str | None = None
    topic: str | None = None
    service_account: str | None = None


def save(route: str, binding: Binding) -> None:
    validate(route, binding)
    write_private(_path(route), asdict(binding))


def validate(route: str, binding: Binding) -> None:
    if not ROUTE.fullmatch(route) or not binding.connection_id or binding.revision < 1:
        raise ValueError("Select a random route and current connection revision.")
    if binding.product not in {"gmail", "calendar", "drive", "chat", "meet"}:
        raise ValueError("Unsupported Google observation product.")
    if not 1 <= len(binding.resources) <= 64 or any(
        not r or len(r) > 500 for r in binding.resources
    ):
        raise ValueError("Select between one and 64 exact resource identities.")
    if binding.callback_url:
        url = urlsplit(binding.callback_url)
        if url.scheme != "https" or not url.hostname or url.query or url.fragment:
            raise ValueError("A callback needs an exact public HTTPS address.")
    if binding.product == "gmail" and (
        not binding.callback_url
        or not binding.topic
        or not binding.topic.startswith("projects/")
        or "/topics/" not in binding.topic
        or not binding.service_account
        or not binding.service_account.endswith(".gserviceaccount.com")
    ):
        raise ValueError(
            "Gmail push needs a project topic and exact authenticated Pub/Sub identity."
        )
    if binding.product in {"chat", "meet"} and binding.callback_url:
        raise ValueError("Workspace Events push is not installed; select bounded resource checks.")
    if binding.product == "chat" and any(not r.startswith("spaces/") for r in binding.resources):
        raise ValueError("Google Chat monitoring selects exact spaces.")
    if binding.product == "meet" and any(not r.startswith("spaces/") for r in binding.resources):
        raise ValueError("Google Meet monitoring selects exact meeting spaces.")


def load(route: str) -> Binding | None:
    if not ROUTE.fullmatch(route):
        return None
    try:
        data = json.loads(_path(route).read_text())
        binding = Binding(
            data["connection_id"],
            cast(Product, data["product"]),
            tuple(data["resources"]),
            data["revision"],
            data.get("callback_url"),
            data.get("topic"),
            data.get("service_account"),
        )
        validate(route, binding)
        return binding
    except (OSError, TypeError, KeyError, ValueError):
        return None


def for_connection(connection_id: str) -> list[tuple[str, Binding]]:
    found: list[tuple[str, Binding]] = []
    for file in paths.credentials_dir().glob("google-event-*.json"):
        route = file.stem.removeprefix("google-event-")
        binding = load(route)
        if binding and binding.connection_id == connection_id:
            found.append((route, binding))
    return found


def remove_connection(connection_id: str) -> None:
    from atlas.integrations.google_channel_bindings import for_route, remove

    for route, _ in for_connection(connection_id):
        for channel in for_route(route):
            remove(channel.id)
        _path(route).unlink(missing_ok=True)


def _path(route: str):
    return paths.credentials_dir() / ("google-event-" + route + ".json")
