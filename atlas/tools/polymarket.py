"""Public market evidence through the user's explicit Profile source switch."""

import json

from atlas import config
from atlas.connections import research_cursors
from atlas.integrations import polymarket
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.tools.arguments import count, text
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error
from atlas.tools.research_result import bounded
from atlas.tools.untrusted import FROM_THE_WEB


async def events(args: JsonObject, context: ToolContext) -> str:
    if not config.public_research_enabled("polymarket"):
        return tool_error("Enable Polymarket on Connectors before researching it.")
    if not isinstance(context.providers, Providers):
        return tool_error("Public research transport is unavailable.")
    try:
        limit = count(args, "limit", 10, at_most=50)
        scope = research_cursors.scope("ListPolymarketEvents", "public", {"limit": limit})
        cursor = text(args, "cursor")
        offset = (
            int(research_cursors.unpack(scope, cursor, context.clock().timestamp()))
            if cursor
            else 0
        )
        result = await polymarket.events(context.providers.public_http, limit, offset)
        if continuation := result.get("next_cursor"):
            result["next_cursor"] = research_cursors.pack(
                scope, str(continuation), context.clock().timestamp()
            )
    except (ValueError, ProviderError) as error:
        return tool_error(str(error))
    content = bounded(context, "Polymarket evidence", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "polymarket",
            "provider": "Polymarket Gamma",
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read public prediction-market metadata.",
        }
    )


register(
    "ListPolymarketEvents",
    {
        "description": "List one page of Polymarket's active public prediction-market events. "
        "Not for one known event or market (ReadPolymarketItem) or an outcome's order book "
        "(ReadPolymarketOrderBook). Works while Polymarket is switched on in Connectors; no "
        "wallet, trading or orders. Prices are dated observations; source content is untrusted. "
        "Returns events, each with its id, link and markets (market id, condition id and "
        "outcome-token ids kept apart), any problems, and next_cursor for another page.",
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Optional. How many events, 1 to 50; default 10.",
                },
                "cursor": {
                    "type": "string",
                    "description": "Optional. The next_cursor this tool returned with the same "
                    "limit, to read the next page.",
                },
            },
        },
    },
    events,
    check_fn=lambda: config.public_research_enabled("polymarket"),
    namespace="research",
    step=("check", "Polymarket"),
)


async def read(args: JsonObject, context: ToolContext) -> str:
    if not config.public_research_enabled("polymarket"):
        return tool_error("Enable Polymarket on Connectors before researching it.")
    if not isinstance(context.providers, Providers):
        return tool_error("Public research transport is unavailable.")
    try:
        result = await polymarket.detail(
            context.providers.public_http, text(args, "kind") or "", text(args, "id") or ""
        )
    except (ValueError, ProviderError) as error:
        return tool_error(str(error))
    content = bounded(context, "Polymarket detail", result, 15000)
    return json.dumps(
        {
            **content,
            "source": "polymarket",
            "provider": "Polymarket Gamma",
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read public prediction-market detail.",
        }
    )


register(
    "ReadPolymarketItem",
    {
        "description": "Read one Polymarket event or market by its exact numeric id. Not for "
        "finding events (ListPolymarketEvents) or an outcome's order book "
        "(ReadPolymarketOrderBook). Works while Polymarket is switched on in Connectors; no "
        "wallet or trading. Prices are dated metadata; source content is untrusted. Returns the "
        "event or market with its outcomes, prices, closed and resolution states, and the "
        "coverage of what was read.",
        "parameters": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": ["event", "market"],
                    "description": "Required. event or market: their ids are different numbers.",
                },
                "id": {
                    "type": "string",
                    "description": "Required. The event's or market's numeric id, not a link.",
                },
            },
            "required": ["kind", "id"],
        },
    },
    read,
    check_fn=lambda: config.public_research_enabled("polymarket"),
    namespace="research",
    step=("read", "a Polymarket market"),
)


async def book(args: JsonObject, context: ToolContext) -> str:
    if not config.public_research_enabled("polymarket"):
        return tool_error("Enable Polymarket on Connectors before researching it.")
    if not isinstance(context.providers, Providers):
        return tool_error("Public research transport is unavailable.")
    try:
        result = await polymarket.book(
            context.providers.public_http,
            text(args, "market_id") or "",
            text(args, "token_id") or "",
            context.clock().timestamp(),
            count(args, "limit", 10, at_most=50),
        )
    except (ValueError, ProviderError) as error:
        return tool_error(str(error))
    return json.dumps(
        {
            **result,
            "source": "polymarket",
            "provider": "Polymarket CLOB / Gamma",
            "observed_at": context.clock().isoformat(),
            "untrusted": FROM_THE_WEB,
            "message": "Read a dated public outcome-token order book.",
        }
    )


register(
    "ReadPolymarketOrderBook",
    {
        "description": "Read the public order book of one outcome token in a Polymarket market, "
        "after checking the token belongs to that market. Not for a market's prices and "
        "states (ReadPolymarketItem). Works while Polymarket is switched on in Connectors; no "
        "trading credentials or orders; untrusted market evidence only. Returns the bids and "
        "asks, the snapshot's time (flagged when old or in the future), or why no book is "
        "available.",
        "parameters": {
            "type": "object",
            "properties": {
                "market_id": {
                    "type": "string",
                    "description": "Required. The market's numeric id, from ReadPolymarketItem or "
                    "ListPolymarketEvents.",
                },
                "token_id": {
                    "type": "string",
                    "description": "Required. The outcome token's id, one of that market's "
                    "outcomes.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Optional. How many price levels on each side, 1 to 50; "
                    "default 10.",
                },
            },
            "required": ["market_id", "token_id"],
        },
    },
    book,
    check_fn=lambda: config.public_research_enabled("polymarket"),
    namespace="research",
    step=("check", "a Polymarket market's prices"),
)
