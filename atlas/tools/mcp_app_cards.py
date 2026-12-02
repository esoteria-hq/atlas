"""An MCP App card for a chat's custom or hosted MCP step: when the tool names a `ui://` app
(`_meta.ui.resourceUri`), its page is read from the same server, as Grok Bot's host reads it
(`readMcpAppResource`), and kept with the tool's arguments and answer for the chat to show under
the reply, sealed
(docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md). A page Atlas
can't read or can't show safely leaves the step as it is: the answer stands alone."""

import base64
import logging
import re
from typing import Any, cast

import httpx

from atlas.connections import custom_mcp as live
from atlas.integrations import mcp
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object
from atlas.integrations.providers import Providers
from atlas.store import mcp_app_cards
from atlas.store.custom_mcp import SavedMcp
from atlas.tools.registry import JsonObject, ToolContext

logger = logging.getLogger(__name__)

# The most an app's page may be; a larger one isn't shown.
MOST_BYTES = 2 * 1024 * 1024
# The most origins an app may name of each kind.
MOST_ORIGINS = 20
# An https origin as a page policy names one: a host (a `*.` wildcard below it allowed), a port.
_ORIGIN = re.compile(r"^https://(\*\.)?[a-z0-9-]+(\.[a-z0-9-]+)+(:[0-9]{1,5})?$")


async def capture(
    context: ToolContext,
    connection: SavedMcp,
    tool: JsonObject,
    arguments: JsonObject,
    answer: dict[str, Any],
) -> None:
    """Keep the app card for this step when `tool` names an app and the run is a chat's."""
    uri = tool.get("app")
    providers = context.providers
    if (
        not isinstance(uri, str)
        or context.trigger != "chat"
        or not context.session_id
        or not isinstance(providers, Providers)
    ):
        return
    try:
        content = await mcp.read_resource(
            providers.custom_http,
            connection.url,
            await live.token(context.database, providers, connection, context.clock().timestamp()),
            uri,
            server=connection.name,
        )
        html = _page(content)
    except (ProviderError, httpx.HTTPError, ValueError) as error:
        logger.warning("MCP App %s of %s not shown: %s", uri, connection.name, error)
        return
    csp = json_object(json_object(json_object(content.get("_meta")).get("ui")).get("csp"))
    mcp_app_cards.add(
        context.database,
        session_id=context.session_id,
        tool_call_id=context.tool_call_id,
        connection_id=connection.id,
        server=connection.name,
        tool=str(tool["name"]),
        uri=uri,
        html=html,
        connect_domains=origins(csp.get("connectDomains")),
        resource_domains=origins(csp.get("resourceDomains")),
        tool_input=arguments,
        tool_result=answer,
        now=context.clock().timestamp(),
    )


def _page(content: dict[str, Any]) -> str:
    """The app's HTML. Raises ValueError for content that isn't an HTML page, or is too large."""
    kind = content.get("mimeType")
    if not isinstance(kind, str) or not kind.lower().startswith("text/html"):
        raise ValueError(f"the app isn't an HTML page ({kind!r})")
    text, blob = content.get("text"), content.get("blob")
    raw = (
        text.encode()
        if isinstance(text, str)
        else base64.b64decode(blob, validate=True)
        if isinstance(blob, str)
        else b""
    )
    if not raw or len(raw) > MOST_BYTES:
        raise ValueError("the app's page is empty or too large")
    return raw.decode()


def origins(named: object) -> list[str]:
    """The https origins an app named, in its order, each once: anything else (http, a path, a
    scheme, a bare wildcard) is left out, as are any past MOST_ORIGINS."""
    listed = cast(list[object], named) if isinstance(named, list) else []
    kept: list[str] = []
    for each in listed:
        if isinstance(each, str):
            origin = each.strip().lower().rstrip("/")
            if _ORIGIN.match(origin) and origin not in kept:
                kept.append(origin)
    return kept[:MOST_ORIGINS]
