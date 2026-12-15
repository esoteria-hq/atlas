"""Exact signed provider callback paths shared by gateway and Profile, without engine imports."""

import re

from starlette.types import Scope

ROUTE = re.compile(r"[0-9a-f]{32}")
MOST_BYTES = 256 * 1024
PROVIDERS = frozenset(
    {
        "linear",
        "slack",
        "google",
        "graph",
        "custom",
        "twilio",
        "whatsapp_business",
        "github",
        "pagerduty",
    }
)


def route_of(scope: Scope) -> tuple[str, str] | None:
    if scope["type"] != "http":
        return None
    parts = scope.get("path", "").split("/")
    if len(parts) != 4 or parts[:2] != ["", "events"] or parts[2] not in PROVIDERS:
        return None
    method = scope.get("method")
    if method != "POST" and not (parts[2] == "whatsapp_business" and method == "GET"):
        return None
    return (parts[2], parts[3]) if ROUTE.fullmatch(parts[3]) else None
