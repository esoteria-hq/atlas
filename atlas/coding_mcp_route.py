"""The Atlas Context MCP bridge's public paths, shared by auth and the profile API:
`POST /coding-mcp/<profile>/mcp`, carrying a coding job's own scoped bearer token
(`atlas.api.coding_mcp`). A leaf: it imports nothing of Atlas."""

import re

from starlette.types import Scope

PREFIX = "/coding-mcp/"
SUFFIX = "/mcp"
_PROFILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")


def profile_of(scope: Scope) -> str | None:
    """The profile a coding MCP request names; None for any other request."""
    path = scope.get("path", "")
    if scope["type"] != "http" or scope.get("method") != "POST":
        return None
    if not path.startswith(PREFIX) or not path.endswith(SUFFIX):
        return None
    profile = path[len(PREFIX) : -len(SUFFIX)]
    return profile if _PROFILE.fullmatch(profile) else None


def address(public_url: str, profile: str) -> str:
    """The full URL a coding agent is given for `profile`'s Atlas Context MCP endpoint."""
    return public_url.rstrip("/") + path(profile)


def path(profile: str) -> str:
    """`profile`'s Atlas Context MCP endpoint as a path alone, for local desktop runs."""
    return f"{PREFIX}{profile}{SUFFIX}"
