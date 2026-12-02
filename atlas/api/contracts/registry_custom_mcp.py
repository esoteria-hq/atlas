"""Hosted MCP enrollment and management RPC declarations."""

from atlas.api.contracts.custom_mcp import (
    McpAttemptChangeParams,
    McpAttemptParams,
    McpCatalogResult,
    McpConnectionParams,
    McpConnectionResult,
    McpConnectParams,
    McpEmpty,
    McpListResult,
    McpStartParams,
    McpStartResult,
    McpUpdateParams,
)
from atlas.api.contracts.mcp_apps import (
    McpAppCallParams,
    McpAppCallResult,
    McpAppListParams,
    McpAppListResult,
)
from atlas.api.contracts.registry_types import MethodContract

MCP_CATALOG = MethodContract(
    "mcp.catalog",
    McpEmpty,
    McpCatalogResult,
    "List hosted MCP presets.",
)
MCP_START = MethodContract(
    "mcp.start",
    McpStartParams,
    McpStartResult,
    "Inspect a hosted MCP connection.",
)
MCP_STATUS = MethodContract(
    "mcp.status",
    McpAttemptParams,
    McpStartResult,
    "Read pending MCP setup.",
)
MCP_CONNECT = MethodContract(
    "mcp.connect",
    McpConnectParams,
    McpConnectionResult,
    "Save selected MCP tools.",
)
MCP_CANCEL = MethodContract(
    "mcp.cancel",
    McpAttemptChangeParams,
    McpEmpty,
    "Cancel pending MCP setup.",
)
MCP_LIST = MethodContract(
    "mcp.list",
    McpEmpty,
    McpListResult,
    "List custom MCP connections.",
)
MCP_UPDATE = MethodContract(
    "mcp.update",
    McpUpdateParams,
    McpConnectionResult,
    "Rename or select current tools.",
)
MCP_REFRESH = MethodContract(
    "mcp.refresh",
    McpConnectionParams,
    McpConnectionResult,
    "Refresh hosted MCP tools.",
)
MCP_REMOVE = MethodContract(
    "mcp.remove",
    McpConnectionParams,
    McpEmpty,
    "Remove a custom MCP connection.",
)
MCP_APP_LIST = MethodContract(
    "mcp_app.list",
    McpAppListParams,
    McpAppListResult,
    "A chat's MCP App cards, oldest first.",
)
MCP_APP_CALL_TOOL = MethodContract(
    "mcp_app.call_tool",
    McpAppCallParams,
    McpAppCallResult,
    "A tool call an MCP App card makes: run only after the user's click in it, only a"
    " tool of its connection whose effect Atlas reads as a read; anything else is refused"
    " with words to ask Atlas in the chat.",
)

MCP_METHODS = (
    MCP_CATALOG,
    MCP_START,
    MCP_STATUS,
    MCP_CONNECT,
    MCP_CANCEL,
    MCP_LIST,
    MCP_UPDATE,
    MCP_REFRESH,
    MCP_REMOVE,
    MCP_APP_LIST,
    MCP_APP_CALL_TOOL,
)
