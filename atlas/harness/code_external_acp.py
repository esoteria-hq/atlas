"""Agent Client Protocol (ACP) types, permission response builder, MCP server mapping, and
JSON-RPC 2.0 stream parser for external Atlas Code harnesses (`antigravity`, `acp:*`)."""

from __future__ import annotations

import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.harness.code_program_json import (
    JsonObject,
    as_dict,
    as_list,
    text_at,
    text_in,
)
from atlas.store.code_sessions import CodeApprovalMode

ACP_INIT, ACP_SESS, ACP_MODEL, ACP_TURN = "init-1", "sess-1", "model-1", "turn-1"
_ACP_READONLY_KINDS = frozenset({"read", "search", "fetch"})
_ACP_READONLY_TOOLS = frozenset({"CodeRead", "CodeGrep", "CodeGlob"})
_ACP_TERMINAL = frozenset({"completed", "failed", "cancelled"})

ACP_CLIENT_INFO: JsonObject = {
    "protocolVersion": 1,
    "clientCapabilities": {
        "fs": {"readTextFile": False, "writeTextFile": False},
        "terminal": False,
    },
    "clientInfo": {"name": "atlas", "version": "1.0.0"},
}

type AcpPermissionDecision = Literal["allow_once", "allow_always", "reject_once", "cancelled"]
type AcpPermissionKind = Literal[
    "allow_once", "allow_always", "reject_once", "reject_always", "other"
]
type AcpMcpTransport = Literal["stdio", "http", "sse"]

_VALID_PERMISSION_KINDS: frozenset[str] = frozenset(
    {"allow_once", "allow_always", "reject_once", "reject_always"}
)


@dataclass(frozen=True)
class AcpMcpServer:
    """One Atlas MCP server forwarded into an ACP `session/new` or `session/load` request."""

    name: str
    transport: AcpMcpTransport
    command: str = ""
    args: tuple[str, ...] = ()
    env: tuple[tuple[str, str], ...] = ()
    url: str = ""
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class AcpPermissionOption:
    """One selectable permission choice offered by an ACP agent."""

    option_id: str
    kind: AcpPermissionKind
    name: str = ""


@dataclass(frozen=True)
class PermissionRequestEvent:
    """An ACP `session/request_permission` prompt awaiting interactive user approval in ask mode."""

    request_id: object
    tool_call_id: str
    tool_name: str
    title: str
    tool_kind: str
    arguments: JsonObject
    options: tuple[AcpPermissionOption, ...]


def rpc_message(method: str, params: JsonObject, req_id: str | None = None) -> JsonObject:
    """Build a JSON-RPC 2.0 request or notification object."""
    payload: JsonObject = {"jsonrpc": "2.0", "method": method, "params": params}
    if req_id is not None:
        payload["id"] = req_id
    return payload


def rpc_error_text(error: object) -> str:
    err_dict = as_dict(error)
    msg = text_at(err_dict, "message") if err_dict is not None else ""
    return msg or (str(error) if error else "ACP harness error.")


def _parse_option_kind(raw: str) -> AcpPermissionKind:
    if raw == "allow_once":
        return "allow_once"
    if raw == "allow_always":
        return "allow_always"
    if raw == "reject_once":
        return "reject_once"
    if raw == "reject_always":
        return "reject_always"
    return "other"


def _parse_acp_options(params: JsonObject | None) -> tuple[AcpPermissionOption, ...]:
    raw_opts = as_list(params.get("options")) if params else []
    parsed: list[AcpPermissionOption] = []
    for raw in raw_opts:
        opt = as_dict(raw)
        if opt is None:
            continue
        oid = text_at(opt, "optionId") or text_at(opt, "id")
        if not oid:
            continue
        raw_kind = text_at(opt, "kind")
        kind = _parse_option_kind(raw_kind) if raw_kind in _VALID_PERMISSION_KINDS else "other"
        parsed.append(AcpPermissionOption(option_id=oid, kind=kind, name=text_at(opt, "name")))
    return tuple(parsed)


def _select_acp_option(
    options: Sequence[AcpPermissionOption], kinds: tuple[AcpPermissionKind, ...]
) -> JsonObject:
    chosen = next((opt for kind in kinds for opt in options if opt.kind == kind), None)
    if chosen is None:
        return {"outcome": "cancelled"}
    return {"outcome": "selected", "optionId": chosen.option_id}


def acp_permission_response(
    request_id: object,
    options: Sequence[AcpPermissionOption],
    decision: AcpPermissionDecision,
) -> JsonObject:
    """Build the JSON-RPC 2.0 response payload for an ACP `session/request_permission` request."""
    if decision == "cancelled" or not options:
        outcome: JsonObject = {"outcome": "cancelled"}
    elif decision == "allow_always":
        outcome = _select_acp_option(options, ("allow_always", "allow_once"))
    elif decision == "allow_once":
        outcome = _select_acp_option(options, ("allow_once", "allow_always"))
    else:
        outcome = _select_acp_option(options, ("reject_once", "reject_always"))
    return {"jsonrpc": "2.0", "id": request_id, "result": {"outcome": outcome}}


def acp_mcp_servers_payload(servers: Sequence[AcpMcpServer], caps: JsonObject) -> list[JsonObject]:
    """Map connected Atlas MCP servers onto the ACP `session/new` `mcpServers` schema."""
    mcp_caps = as_dict(caps.get("mcpCapabilities")) or {}
    supports_http = bool(mcp_caps.get("http"))
    supports_sse = bool(mcp_caps.get("sse"))
    seen_names: set[str] = set()
    out: list[JsonObject] = []
    for server in servers:
        name = server.name.strip()
        if not name or name in seen_names:
            continue
        entry = _mcp_server_entry(
            server, name, supports_http=supports_http, supports_sse=supports_sse
        )
        if entry is not None:
            seen_names.add(name)
            out.append(entry)
    return out


def _mcp_server_entry(
    server: AcpMcpServer,
    name: str,
    *,
    supports_http: bool,
    supports_sse: bool,
) -> JsonObject | None:
    if server.transport == "stdio":
        command = server.command.strip()
        if not command:
            return None
        resolved = command if os.path.isabs(command) else (shutil.which(command) or command)
        return {
            "name": name,
            "command": resolved,
            "args": list(server.args),
            "env": [{"name": k, "value": v} for k, v in server.env],
        }
    url = server.url.strip()
    if not url:
        return None
    headers: list[JsonObject] = [{"name": k, "value": v} for k, v in server.headers]
    if server.transport == "http" and supports_http:
        return {"type": "http", "name": name, "url": url, "headers": headers}
    wants_sse = server.transport == "sse" or (
        server.transport == "http" and url.rstrip("/").endswith("/sse")
    )
    if wants_sse and supports_sse:
        return {"type": "sse", "name": name, "url": url, "headers": headers}
    return None


def is_readonly_acp_tool(tool_kind: str, canonical_name: str) -> bool:
    return tool_kind in _ACP_READONLY_KINDS or canonical_name in _ACP_READONLY_TOOLS


def is_terminal_acp_status(status: str) -> bool:
    return status in _ACP_TERMINAL


def acp_output_text(update: JsonObject) -> str:
    for key in ("rawOutput", "output", "content"):
        if update.get(key) is not None:
            return text_in(update[key])
    return ""


def acp_open_session_message(
    cwd: str,
    mcp_servers: Sequence[AcpMcpServer],
    external_session_id: str | None,
    caps: JsonObject,
) -> tuple[JsonObject | None, bool]:
    """Return `(jsonrpc_message, loading)` for opening or loading an ACP session."""
    base: JsonObject = {"cwd": cwd, "mcpServers": acp_mcp_servers_payload(mcp_servers, caps)}
    if external_session_id is None:
        return rpc_message("session/new", base, ACP_SESS), False
    if not caps.get("loadSession"):
        return None, False
    return rpc_message("session/load", {"sessionId": external_session_id, **base}, ACP_SESS), True


def acp_after_session_messages(sid: str, model: str | None, prompt: str) -> list[JsonObject]:
    """Build optional `session/set_model` and `session/prompt` RPC payloads."""
    out: list[JsonObject] = []
    if model:
        out.append(
            rpc_message("session/set_model", {"sessionId": sid, "modelId": model}, ACP_MODEL)
        )
    prompt_msg: JsonObject = {"sessionId": sid, "prompt": [{"type": "text", "text": prompt}]}
    out.append(rpc_message("session/prompt", prompt_msg, ACP_TURN))
    return out


def acp_permission_action(
    req_id: object,
    raw_params: object,
    mode: CodeApprovalMode,
) -> tuple[JsonObject | None, tuple[AcpPermissionOption, ...], JsonObject | None]:
    """Return `(immediate_response, options, tool_call)` for a `session/request_permission` call."""
    params = as_dict(raw_params)
    options = _parse_acp_options(params)
    if not options:
        return acp_permission_response(req_id, (), "cancelled"), (), None
    if mode == "auto":
        return acp_permission_response(req_id, options, "allow_once"), options, None
    if mode == "plan":
        return acp_permission_response(req_id, options, "reject_once"), options, None
    tc = as_dict(params.get("toolCall")) if params else None
    return None, options, tc


def acp_output_delta(prev: str, latest: str, status: str) -> tuple[str, str]:
    """Advance cumulative ACP tool output and return `(new_prev, stream_delta)`."""
    if latest and not is_terminal_acp_status(status):
        delta = latest[len(prev) :] if latest.startswith(prev) else latest
        return (latest if latest.startswith(prev) else prev + latest), delta
    return (latest if latest else prev), ""


def acp_session_update_fields(obj: JsonObject) -> tuple[str, JsonObject] | None:
    """Extract `(update_kind, update_dict)` from a `session/update` notification."""
    params = as_dict(obj.get("params"))
    update = as_dict(params.get("update")) if params else None
    if update is None:
        return None
    return (text_at(update, "sessionUpdate") or text_at(update, "type")), update


def acp_unsupported_method_error(req_id: object) -> JsonObject:
    err: JsonObject = {"code": -32601, "message": "Unsupported client method."}
    return {"jsonrpc": "2.0", "id": req_id, "error": err}
