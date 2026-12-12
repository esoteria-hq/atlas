"""Route broker isolation: read-only identity checks, ownership writes only on fresh CI profiles."""

import json
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from probes import Failed
from probes import expect as _expect
from probes import probe as _probe

SOCKET = Path("/run/atlas-routes/broker.sock")
Check = tuple[str, Callable[[], None]]


class _Profile(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def user(self) -> str: ...


def checks(a: _Profile, b: _Profile, *, create: bool = False) -> list[Check]:
    """Only `create` may register a route; normal deploy smoke never changes the registry."""

    def ask(user: str, request: dict[str, str]) -> dict[str, Any]:
        asked = json.dumps(request)
        return _probe(["runuser", "-u", user, "--"], "broker", SOCKET, asked)

    route = secrets.token_hex(16)
    connection = f"conformance-{route}"
    claim = {"op": "route", "provider": "graph", "route": route, "connection_id": connection}

    def turns_away_strangers() -> None:
        _expect(
            ask("atlas-gateway", claim).get("error"),
            "Only Atlas's profiles may use the route broker.",
        )

    def never_as_another() -> None:
        _expect(
            ask(a.user, {**claim, "profile": b.name}).get("error"),
            "A profile routes only its own notices.",
        )

    def never_anothers_route() -> None:
        registered = ask(a.user, claim)
        if not registered.get("callback_url"):
            raise Failed(f"can't register probe route: {registered}")
        try:
            _expect(ask(b.user, claim).get("error"), "That route belongs to another profile.")
        finally:
            _expect(ask(a.user, {"op": "forget", "connection_id": connection}), {"forgotten": True})

    checks: list[Check] = [
        ("the route broker turns away anyone but the profiles", turns_away_strangers),
        (f"{a.name} can't route notices as {b.name}", never_as_another),
    ]
    if create:
        checks.append((f"{b.name} can't take {a.name}'s notice route", never_anothers_route))
    return checks
