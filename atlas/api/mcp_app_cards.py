"""MCP App cards over the socket: `mcp_app.list`, the `mcp_app.card` event
and `mcp_app.call_tool`, the tool calls an app makes. A call runs only
after the user's click in the app, only for a tool its connection has switched on, and only when
Atlas's own check of the effect (the one the model's calls get, `mcp_effects`) reads it as a read;
anything that changes something is refused to the app, with words to ask Atlas in the chat, where
Auto Review and the floor apply
(docs/adr/2026-11-02-mcp-app-cards-run-sealed-and-call-back-through-the-engine.md)."""

import sqlite3
from collections import deque
from collections.abc import Callable
from typing import Any, cast

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from atlas.api.contracts.events import JsonValue
from atlas.api.contracts.mcp_apps import (
    McpAppCallParams,
    McpAppCallResult,
    McpAppCard,
    McpAppCardPayload,
    McpAppListParams,
    McpAppListResult,
    McpAppPage,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.connections import custom_mcp as live
from atlas.integrations import mcp
from atlas.integrations.errors import ProviderError
from atlas.store import mcp_app_cards
from atlas.store.mcp_app_cards import McpAppCard as StoredCard
from atlas.store.mcp_app_cards import McpAppPage as StoredPage

# What the app is told when it asks for anything but a read.
ASK_IN_THE_CHAT = (
    "This changes something in {server}. Ask Atlas in the chat to do it, so you can review it."
)
# The most calls one card's app makes in a minute: each costs Atlas's effect check and a call to
# its server, so an app that keeps asking, after one click, is held there.
MOST_CALLS = 10
_WINDOW_SECONDS = 60.0
_recent: dict[str, deque[float]] = {}
_running: set[str] = set()


def view(card: StoredCard) -> McpAppCard:
    return McpAppCard(
        id=card.id,
        session_id=card.session_id,
        tool_call_id=card.tool_call_id,
        server=card.server,
        tool=card.tool,
        page_id=card.page_id,
        tool_input=cast(dict[str, JsonValue], card.tool_input),
        tool_result=cast(dict[str, JsonValue], card.tool_result),
    )


def page_view(page: StoredPage) -> McpAppPage:
    return McpAppPage(
        id=page.id,
        html=page.html,
        connect_domains=list(page.connect_domains),
        resource_domains=list(page.resource_domains),
    )


def asked_by(database: sqlite3.Connection) -> Callable[[str, str], McpAppCardPayload | None]:
    """The app card a step answered with, with its page, by session and call id, as live runs
    publish it."""

    def find(session_id: str, call_id: str) -> McpAppCardPayload | None:
        card = mcp_app_cards.of_call(database, session_id, call_id)
        if card is None:
            return None
        [page] = mcp_app_cards.pages(database, [card.page_id])
        return McpAppCardPayload(card=view(card), page=page_view(page))

    return find


async def listing(connection: Any, params: McpAppListParams) -> McpAppListResult:
    cards = mcp_app_cards.of_session(connection.database, params.session_id)
    pages = mcp_app_cards.pages(connection.database, [card.page_id for card in cards])
    return McpAppListResult(
        cards=[view(card) for card in cards], pages=[page_view(page) for page in pages]
    )


def admit_call(card_id: str, now: float) -> None:
    """Refuses a call while the card's last one runs, or past MOST_CALLS in a minute. Calls past
    the minute are dropped for every card, so cards whose apps went quiet leave nothing kept."""
    if card_id in _running:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "The app's last call is still running.")
    for each in list(_recent):
        calls = _recent[each]
        while calls and calls[0] <= now - _WINDOW_SECONDS:
            calls.popleft()
        if not calls:
            del _recent[each]
    recent = _recent.setdefault(card_id, deque())
    if len(recent) >= MOST_CALLS:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS, "The app made too many calls; wait a minute and try again."
        )
    recent.append(now)


async def call_tool(connection: Any, params: McpAppCallParams) -> McpAppCallResult:
    if not params.user_activated:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "The app asks only after a click in it.")
    card = mcp_app_cards.find(connection.database, params.card_id)
    service = connection.accounts.custom_mcp
    if card is None or service is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "This app isn't in the chat any more.")
    now = connection.accounts.clock().timestamp()
    admit_call(card.id, now)
    _running.add(card.id)
    try:
        return await _call(connection, service, card, params, now)
    finally:
        _running.discard(card.id)


async def _call(
    connection: Any, service: Any, card: StoredCard, params: McpAppCallParams, now: float
) -> McpAppCallResult:
    try:
        saved = await live.refresh(connection.database, service.providers, card.connection_id, now)
        tool = next((t for t in saved.tools if t["name"] == params.name and t["enabled"]), None)
        if saved.state != "connected" or tool is None:
            raise ValueError(f"{saved.name} doesn't offer that to its app here.")
        Draft202012Validator(tool["input_schema"]).validate(params.arguments)  # pyright: ignore[reportUnknownMemberType] - jsonschema leaves validate's arguments untyped
        effect = await connection.agent.inspect_mcp_effect(
            {
                "connection_id": saved.id,
                "server": saved.url,
                "tool_contract": {k: tool[k] for k in ("name", "description", "input_schema")},
                "arguments": params.arguments,
            }
        )
        if effect.get("kind") != "read":
            raise ValueError(ASK_IN_THE_CHAT.format(server=saved.name))
        answer = await mcp.call_tool_result(
            service.providers.custom_http,
            saved.url,
            await live.token(connection.database, service.providers, saved, now),
            params.name,
            dict(params.arguments),
            server=saved.name,
            strict=True,
        )
    except (ValueError, ValidationError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except (ProviderError, httpx.HTTPError) as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, f"{card.server} didn't answer the app.") from error
    return McpAppCallResult(result=cast(dict[str, JsonValue], answer))


MCP_APP_ANSWERS = (
    rpc("mcp_app.list", listing, "A chat's MCP App cards, oldest first."),
    rpc(
        "mcp_app.call_tool",
        call_tool,
        (
            "A tool call an MCP App card makes: run only after the user's click in it, only a"
            " tool of its connection whose effect Atlas reads as a read; anything else is"
            " refused with words to ask Atlas in the chat."
        ),
    ),
)
