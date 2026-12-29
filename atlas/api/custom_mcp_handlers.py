"""Authenticated hosted MCP JSON-RPC handlers in the existing engine transport."""

import contextlib
from typing import Any

import httpx
from jsonschema.exceptions import SchemaError

from atlas import work_areas
from atlas.api import connect_cards
from atlas.api.contracts.custom_mcp import (
    McpAttemptChangeParams,
    McpAttemptParams,
    McpCatalogResult,
    McpConnectionParams,
    McpConnectionResult,
    McpConnectParams,
    McpEmpty,
    McpListResult,
    McpPresetView,
    McpStartParams,
    McpStartResult,
    McpUpdateParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.custom_mcp import HostedMcp, view
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.connections import custom_mcp as live
from atlas.hosted_mcp_catalog import presets, problem
from atlas.integrations import mcp_stdio
from atlas.integrations.errors import ProviderError
from atlas.integrations.oauth import OAuthError
from atlas.store import custom_mcp, lost_access


def _service(connection: Any) -> HostedMcp:
    service: HostedMcp | None = connection.accounts.custom_mcp
    if service is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Custom MCP connections are unavailable.")
    return service


def oauth_error_message(error: OAuthError) -> str:
    if error.error == "no_client_description":
        return (
            "This server requires an HTTPS public URL for Atlas's OAuth client description "
            "(not available on localhost). Put Atlas behind HTTPS or connect with a Bearer token."
        )
    if error.error == "no_registration":
        return (
            "This server does not support automatic OAuth client registration. "
            "Connect with a Bearer token instead."
        )
    raw = str(error)
    prefix = f"{error.error}: "
    detail = raw[len(prefix) :].strip() if raw.startswith(prefix) else ""
    if detail:
        return detail
    return (
        "This server requires sign-in setup Atlas cannot complete automatically. "
        "Use a supported Bearer token or a compatible OAuth server."
    )


async def start(connection: Any, params: McpStartParams) -> McpStartResult:
    try:
        return await _service(connection).start(
            params,
            connection.accounts.clock().timestamp(),
            connection.public_url,
            client=connection.client,
        )
    except (ValueError, SchemaError) as error:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            str(error)
            if isinstance(error, ValueError)
            else "The server returned an unsupported tool schema.",
        ) from error
    except OAuthError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, oauth_error_message(error)) from error
    except ProviderError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except (httpx.HTTPError, TimeoutError) as error:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "The MCP server could not be connected. "
            "Check its address and authentication requirements.",
        ) from error


async def status(connection: Any, params: McpAttemptParams) -> McpStartResult:
    try:
        return _service(connection).status(
            params.attempt_id, connection.accounts.clock().timestamp()
        )
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def connect(connection: Any, params: McpConnectParams) -> McpConnectionResult:
    now = connection.accounts.clock().timestamp()
    try:
        saved = _service(connection).connect(params, now)
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    _after_connect(connection, now)
    return McpConnectionResult(connection=saved)


def _after_connect(connection: Any, now: float) -> None:
    database = getattr(connection, "database", None)
    if database is None:
        return
    sessions = getattr(connection, "sessions", None)
    agent = getattr(connection, "agent", None)
    if sessions is not None:
        approvals = None
        with contextlib.suppress(RuntimeError, AttributeError):
            approvals = getattr(sessions, "approvals", None)
        if approvals is not None:
            approvals.refresh()
    if agent is not None and sessions is not None:
        connect_cards.carry_on_connected(agent, sessions, database, now)
    lost_access.resume(database, now)


async def cancel(connection: Any, params: McpAttemptParams) -> McpEmpty:
    _service(connection).cancel(params.attempt_id)
    return McpEmpty()


async def listing(connection: Any, _: McpEmpty) -> McpListResult:
    return McpListResult(connections=[view(c) for c in custom_mcp.listing(connection.database)])


async def catalog(connection: Any, _: McpEmpty) -> McpCatalogResult:
    return McpCatalogResult(
        presets=[
            McpPresetView.model_validate(
                {
                    **p.model_dump(exclude={"source", "starts_on", "meeting_notes"}),
                    "business": work_areas.hosted_category(p),
                    "offered": problem(p) is None,
                    "problem": problem(p),
                    "checks_meeting_notes": bool(p.meeting_notes),
                }
            )
            for p in presets()
        ]
    )


async def update(connection: Any, params: McpUpdateParams) -> McpConnectionResult:
    try:
        name = params.name.strip() if params.name is not None else None
        if name == "":
            raise ValueError("Name this connection first.")
        current = custom_mcp.get(connection.database, params.connection_id)
        if params.selected_tools is not None and params.expected_revision != current.revision:
            raise ValueError(
                "Tools changed. Refresh and review their current definitions before saving."
            )
        saved = custom_mcp.update(
            connection.database, params.connection_id, name=name, selected=params.selected_tools
        )
        return McpConnectionResult(connection=view(saved))
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


async def refresh(connection: Any, params: McpConnectionParams) -> McpConnectionResult:
    try:
        providers = _service(connection).providers
        with mcp_stdio.keeping(providers.local_mcp, None):
            saved = await live.refresh(
                connection.database,
                providers,
                params.connection_id,
                connection.accounts.clock().timestamp(),
            )
        return McpConnectionResult(connection=view(saved))
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    except (ProviderError, httpx.HTTPError, SchemaError) as error:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Tools could not be refreshed. Check connection access and try again.",
        ) from error


async def remove(connection: Any, params: McpConnectionParams) -> McpEmpty:
    try:
        await _service(connection).remove(params.connection_id)
        return McpEmpty()
    except ValueError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error


MCP_ANSWERS = (
    rpc("mcp.catalog", catalog, "List hosted MCP presets."),
    rpc("mcp.start", start, "Inspect a hosted MCP connection."),
    rpc("mcp.status", status, "Read pending MCP setup."),
    rpc("mcp.connect", connect, "Save selected MCP tools."),
    rpc("mcp.cancel", cancel, "Cancel pending MCP setup.", params=McpAttemptChangeParams),
    rpc("mcp.list", listing, "List custom MCP connections."),
    rpc("mcp.update", update, "Rename or select current tools."),
    rpc("mcp.refresh", refresh, "Refresh hosted MCP tools."),
    rpc("mcp.remove", remove, "Remove a custom MCP connection."),
)
