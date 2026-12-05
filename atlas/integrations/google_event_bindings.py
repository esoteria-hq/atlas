"""Protected Google event bindings select accounts, products and bounded resources."""

from dataclasses import asdict, dataclass
from typing import Literal, cast
from urllib.parse import urlsplit

from atlas import paths
from atlas.integrations.tokens import read_private, write_private
from atlas.source_event_route import ROUTE

type Product = Literal["gmail", "calendar", "drive"]
# A Drive binding's resource for every change in the rep's Drive (files they own or that are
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
    if binding.product not in {"gmail", "calendar", "drive"}:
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


def load(route: str) -> Binding | None:
    if not ROUTE.fullmatch(route):
        return None
    try:
        data = read_private(_path(route))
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
    """Every binding of the connection, with its channels, including one `load` no longer takes:
    a Chat or Meet binding an older Atlas saved. A file that won't open here (CredentialsShut) or
    isn't JSON names no connection, so it stays."""
    from atlas.integrations.google_channel_bindings import for_route, remove

    for file in paths.credentials_dir().glob("google-event-*.json"):
        try:
            saved: object = read_private(file)
        except (OSError, ValueError):
            continue
        if (
            not isinstance(saved, dict)
            or cast(dict[str, object], saved).get("connection_id") != connection_id
        ):
            continue
        for channel in for_route(file.stem.removeprefix("google-event-")):
            remove(channel.id)
        file.unlink(missing_ok=True)


def _path(route: str):
    return paths.credentials_dir() / ("google-event-" + route + ".json")
