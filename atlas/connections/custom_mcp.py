"""Live hosted MCP contracts and token lifecycle through selected profile-owned slots."""

import sqlite3
from typing import cast

from atlas import paths
from atlas.authority import check_research
from atlas.hosted_mcp_catalog import require_url
from atlas.integrations import mcp_sign_in, mcp_stdio
from atlas.integrations.custom_mcp import discover, discover_stdio, endpoint, server
from atlas.integrations.errors import ProviderError
from atlas.integrations.oauth import OAuthError, SignedOut
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import (
    Tokens,
    TokensLock,
    check_sealing,
    load_tokens,
    read_private,
    save_tokens,
)
from atlas.store import connections, custom_mcp
from atlas.store.custom_mcp import SavedMcp
from atlas.store.db import transaction

_LOCK_LOOK_SECONDS = 0.1


async def token(
    database: sqlite3.Connection,
    providers: Providers,
    saved: SavedMcp,
    now: float,
    *,
    force: bool = False,
) -> str:
    """Only this slot's current credential. One refresh at a time, across processes; a call that
    finds the token already refreshed uses it."""
    endpoint(saved.url)
    require_url(saved.url, saved.preset_id)
    current = custom_mcp.get(database, saved.id)
    if current.generation != saved.generation or current.state != "connected":
        raise ValueError("Reconnect or inspect this changed custom connection in Connectors.")
    if saved.auth == "anonymous":
        return ""
    stored = load_tokens(saved.credential_id)
    if stored is None:
        raise ValueError("Reconnect this custom MCP in Connectors.")
    if saved.auth != "oauth" or (
        not force and (stored.expires_at is None or stored.expires_at > now + 60)
    ):
        return stored.access_token
    async with providers.operation_lock("tokens:" + saved.credential_id):
        return await _refreshed(database, providers, saved, stored, now)


async def _refreshed(
    database: sqlite3.Connection,
    providers: Providers,
    saved: SavedMcp,
    stored: Tokens,
    now: float,
) -> str:
    lock = TokensLock(saved.credential_id)
    while not lock.take():
        check_research()
        await providers.wait(_LOCK_LOOK_SECONDS)
    try:
        current = custom_mcp.get(database, saved.id)
        if current.generation != saved.generation:
            raise ValueError("This connection changed while refreshing.")
        latest = load_tokens(saved.credential_id)
        if latest is None:
            raise ValueError("Reconnect this custom MCP in Connectors.")
        if latest.access_token != stored.access_token:
            return latest.access_token
        if not latest.refresh_token:
            raise SignedOut("no_refresh_token")
        check_sealing()
        fresh = await mcp_sign_in.refresh(
            server(saved.url, saved.registration), providers.custom_http, latest, now=now
        )
        with transaction(database):
            current = custom_mcp.get(database, saved.id)
            if current.generation != saved.generation:
                raise ValueError("This connection changed while refreshing.")
            check_research()
            save_tokens(saved.credential_id, fresh)
        return fresh.access_token
    except SignedOut as error:
        refused(database, saved, "Sign in again from Connectors.")
        raise ValueError("Reconnect this custom MCP in Connectors.") from error
    finally:
        lock.release()


def load_stdio_env(saved: SavedMcp) -> dict[str, str]:
    """Load the sealed environment variables for a local stdio MCP connection."""
    mcp_stdio.require_self_hosted()
    if not saved.env_keys:
        return {}
    path = paths.credentials_dir() / f"{saved.credential_id}.json"
    try:
        stored = read_private(path)
    except FileNotFoundError as error:
        raise ValueError("Reconnect this local MCP server in Connectors.") from error
    secrets: object = (
        cast(dict[object, object], stored).get("secrets") if isinstance(stored, dict) else None
    )
    if not isinstance(secrets, dict):
        raise ValueError("Reconnect this local MCP server in Connectors.")
    return {
        k: v
        for k, v in cast(dict[object, object], secrets).items()
        if isinstance(k, str) and isinstance(v, str)
    }


async def refresh(
    database: sqlite3.Connection, providers: Providers, connection_id: str, now: float
) -> SavedMcp:
    """Reconcile remote contracts; new/changed tools stay off and 401 repairs remain bounded."""
    old = custom_mcp.get(database, connection_id)
    if old.transport == "stdio":
        env = load_stdio_env(old)
        tools = await discover_stdio(old.command, old.args, env)
    else:
        access = await token(database, providers, old, now)
        try:
            tools = await discover(providers.custom_http, old.url, access)
        except ProviderError as error:
            if error.kind != "token_refused":
                raise
            if old.auth != "oauth":
                refused(database, old, "The server refused this credential.")
                raise ValueError("Reconnect this custom MCP in Connectors.") from error
            access = await token(database, providers, old, now, force=True)
            try:
                tools = await discover(providers.custom_http, old.url, access)
            except ProviderError as second:
                if second.kind == "token_refused":
                    refused(database, old, "Sign in again from Connectors.")
                    raise ValueError("Reconnect this custom MCP in Connectors.") from second
                raise
    current = custom_mcp.get(database, connection_id)
    if current.generation != old.generation:
        raise ValueError("This connection changed while its tools were being read.")
    return custom_mcp.refresh(
        database, connection_id, [{**t, "digest": custom_mcp.digest(t)} for t in tools], now
    )


def refused(database: sqlite3.Connection, saved: SavedMcp, problem: str) -> None:
    """Mark only the refused credential generation; a late failure cannot break a replacement."""
    with transaction(database):
        current = custom_mcp.get(database, saved.id)
        if current.generation != saved.generation:
            raise ValueError("This connection changed while the old credential was being checked.")
        account = connections.find_connection(database, saved.id)
        connections.mark_needs_reconnect(database, account, problem)


async def repair_refusal(
    database: sqlite3.Connection, providers: Providers, saved: SavedMcp, now: float
) -> str:
    """Repair authorization for a later explicit attempt; never replay a refused business call."""
    if saved.auth == "oauth":
        try:
            await token(database, providers, saved, now, force=True)
        except OAuthError:
            refused(database, saved, "Sign in again from Connectors.")
            return "Reconnect this custom MCP in Connectors. Authorization could not be refreshed."
        return "Authorization was refreshed. The tool was not replayed. Try the request again."
    refused(database, saved, "The server refused this credential.")
    return "Reconnect this custom MCP in Connectors. The server refused access."
