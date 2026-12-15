"""Which tools the user's stored connections and Macs serve now: the ones a chat's
<dynamic_tool_catalog> lists."""

import sqlite3
from collections.abc import Collection
from contextlib import suppress

from atlas.apps import switched_off
from atlas.config import finance_switched_on
from atlas.connections.reach import does
from atlas.store import custom_mcp, devices, vault
from atlas.store.connections import Connection, list_connections
from atlas.tools.registry import (
    Account,
    OnTheMac,
    needs_of,
    serve_tools_by,
    serve_working_tools_by,
)


def _served_tools(
    database: sqlite3.Connection, names: Collection[str], *, working_only: bool
) -> frozenset[str]:
    connections = [
        c
        for c in list_connections(database)
        if switched_off(c.provider) is None and (not working_only or c.state == "connected")
    ]
    custom_entries = custom_mcp.listing(database)
    has_custom = any(not working_only or c.state == "connected" for c in custom_entries)
    has_vault_cards = False
    with suppress(vault.VaultUnavailable):
        has_vault_cards = bool(vault.payment_cards(database))

    def serves(connection: Connection, kind: str | None, provider: str | None) -> bool:
        return (
            (provider is None or connection.provider == provider)
            and (kind is None or does(connection, kind))
            and finance_switched_on(connection.provider)
        )

    def works(name: str) -> bool:
        match needs_of(name):
            case None:
                return True
            case OnTheMac(connector):
                return bool(devices.with_connector(database, connector))
            case Account(kind, provider):
                if name == "RequestCardPurchase" and has_vault_cards:
                    return True
                return (kind == "apps" and has_custom) or any(
                    serves(connection, kind, provider) for connection in connections
                )

    return frozenset(name for name in names if works(name))


def tools_connected(database: sqlite3.Connection, names: Collection[str]) -> frozenset[str]:
    """The tools among `names` that work now: each that needs nothing, each whose account a
    connection serves (any state: one needing reconnecting is still the user's), the apps tools
    once a custom MCP server is added, and each Mac tool while a Mac has its app switched on."""
    return _served_tools(database, names, working_only=False)


def tools_working(database: sqlite3.Connection, names: Collection[str]) -> frozenset[str]:
    """The tools among `names` backed by a currently connected account or Mac (excluding
    connections in `needs_reconnect`), used to gate inline tool disclosure."""
    return _served_tools(database, names, working_only=True)


serve_tools_by(tools_connected)
serve_working_tools_by(tools_working)
