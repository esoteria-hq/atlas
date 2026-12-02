"""The exact public Linear event path and body bound shared by gateway and profile."""

import re

from starlette.types import Scope

PREFIX = "/events/linear/"
MOST_BYTES = 256 * 1024
ROUTE = re.compile(r"[0-9a-f]{32}")


def route_of(scope: Scope) -> str | None:
    path = scope.get("path", "")
    if scope["type"] != "http" or scope.get("method") != "POST" or not path.startswith(PREFIX):
        return None
    route = path.removeprefix(PREFIX)
    return route if ROUTE.fullmatch(route) else None
