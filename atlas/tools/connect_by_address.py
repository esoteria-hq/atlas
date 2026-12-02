"""ask_to_connect by a server's address (Grok Bot's AddMcpServer, which runs SearchPlugins first):
what Atlas's catalog already has at that address comes first, a hosted entry or one of Atlas's own
apps reached through MCP; any other address must pass Add custom MCP's own checks."""

from dataclasses import dataclass
from urllib.parse import urlsplit

from atlas import apps
from atlas import hosted_mcp_catalog as hosted
from atlas.integrations.custom_mcp import endpoint
from atlas.web_origins import ascii_host


@dataclass(frozen=True)
class Found:
    """What a Connect card waits for: `connector`, and for a custom MCP server its `server_url`;
    `name` is how the user's step names it."""

    connector: str
    server_url: str
    name: str


@dataclass(frozen=True)
class Unavailable:
    """The catalog has it, switched off here: a finding for Atlas to tell the user, in `words`."""

    words: str


def found_at(typed: str) -> Found | Unavailable:
    """What connecting the server at `typed` means. Raises ValueError, in the user's words, for an
    address Add custom MCP would refuse (not public https, credentials in it, a switched-off
    connector's host)."""
    address = endpoint(typed)
    host = _host(address)
    preset = hosted.at(address) or next(
        (each for each in hosted.presets() if _host(each.url) == host), None
    )
    if preset is not None:
        if refused := hosted.problem(preset):
            return Unavailable(refused)
        return Found("custom_mcp", preset.url, preset.name)
    for app in apps.APPS:
        if (
            isinstance(app.route, apps.McpRoute)
            and app.route.address
            and (_host(app.route.address) == host)
        ):
            return Found(app.id, "", app.name)
    return Found("custom_mcp", address, host)


def _host(url: str) -> str:
    return ascii_host(urlsplit(url).hostname or "").rstrip(".").casefold()
