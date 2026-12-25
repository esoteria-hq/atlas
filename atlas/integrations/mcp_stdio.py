"""Local stdio MCP client for self-hosted Atlas: runs a user-configured command without a shell,
passes a minimal sanitized environment plus sealed per-connection secrets, and speaks MCP
JSON-RPC 2.0 over newline-delimited stdin/stdout."""

import asyncio
import contextlib
import json
import os
import re
import shutil
import sys
from collections.abc import Mapping, Sequence
from typing import Any, cast

from atlas import config, process_families
from atlas.authority import check_research
from atlas.integrations import mcp
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object
from atlas.process_families import Family

_MAX_LINE_BYTES = 2 * 1024 * 1024
_TIMEOUT_SECONDS = 20.0
_MAX_ARGS = 64
_MAX_ENV = 64
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_BLOCKED_ENV_KEYS = frozenset({"ATLAS_VAULT_KEY", "ATLAS_HOME"})
_SAFE_INHERITED_ENV = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "TMPDIR",
        "TMP",
        "TEMP",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "NODE_PATH",
        "NVM_DIR",
        "UV_CACHE_DIR",
        "PYTHONUTF8",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "SYSTEMROOT",
        "COMSPEC",
        "APPDATA",
        "LOCALAPPDATA",
        "USERPROFILE",
        "PATHEXT",
    }
)


def require_self_hosted() -> None:
    if not config.capabilities().local_stdio_mcp:
        raise ValueError("Local stdio MCP servers are only available on self-hosted Atlas.")


def validate_command(
    command: str, args: Sequence[str], env: Mapping[str, str]
) -> tuple[str, tuple[str, ...], dict[str, str]]:
    """Validate a local stdio MCP command, its argument list, and optional environment variables."""
    require_self_hosted()
    cleaned = command.strip()
    if not cleaned or len(cleaned) > 512 or "\x00" in cleaned or "\n" in cleaned or "\r" in cleaned:
        raise ValueError("Enter a valid executable command for this local MCP server.")
    if len(args) > _MAX_ARGS:
        raise ValueError("Too many command arguments for this local MCP server.")
    clean_args: list[str] = []
    for item in args:
        if len(item) > 4096 or "\x00" in item:
            raise ValueError(
                "Command arguments contain unsupported characters or exceed size limits."
            )
        clean_args.append(item)
    if len(env) > _MAX_ENV:
        raise ValueError("Too many environment variables for this local MCP server.")
    clean_env: dict[str, str] = {}
    for key, value in env.items():
        if not _ENV_NAME.match(key) or key in _BLOCKED_ENV_KEYS:
            raise ValueError(f"Unsupported environment variable name: {key!r}.")
        if len(value) > 16384 or "\x00" in value:
            raise ValueError(
                f"Environment variable {key} exceeds size limits or has invalid bytes."
            )
        clean_env[key] = value
    return cleaned, tuple(clean_args), clean_env


def _child_env(extra: Mapping[str, str]) -> dict[str, str]:
    base = {k: v for k, v in os.environ.items() if k in _SAFE_INHERITED_ENV}
    base.update(extra)
    return base


async def _send(process: asyncio.subprocess.Process, payload: dict[str, Any]) -> None:
    assert process.stdin is not None
    line = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
    process.stdin.write(line)
    await process.stdin.drain()


async def _read_response(
    process: asyncio.subprocess.Process, request_id: int, server: str
) -> dict[str, Any]:
    assert process.stdout is not None
    for _ in range(256):
        try:
            raw = await process.stdout.readline()
        except ValueError as error:
            raise ProviderError("failed", f"{server} sent an oversized MCP message.") from error
        if not raw:
            stderr = ""
            if process.stderr is not None:
                with contextlib.suppress(OSError):
                    stderr = (
                        (await process.stderr.read(4096)).decode("utf-8", errors="replace").strip()
                    )
            detail = f" ({stderr.splitlines()[0][:160]})" if stderr else ""
            raise ProviderError("failed", f"{server} exited before answering.{detail}")
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            continue
        try:
            message = json_object(json.loads(text))
        except (ValueError, RecursionError):
            continue
        if message.get("id") != request_id or ("result" not in message and "error" not in message):
            continue
        error = json_object(message.get("error"))
        if error:
            raise ProviderError("failed", f"{server} refused: {error.get('message') or error}.")
        return json_object(message.get("result"))
    raise ProviderError("failed", f"{server} did not answer Atlas's request.")


async def _gone(process: asyncio.subprocess.Process) -> bool:
    """Whether the server and all it started that holds its output leave within a second."""
    assert process.stdout is not None
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout(1.0):
            while await process.stdout.read(65536):
                pass
            await process.wait()
            return True
    return False


async def _close(process: asyncio.subprocess.Process, family: Family) -> None:
    """Close the server's input, as MCP's stdio transport asks, and end whatever stays. A launcher
    such as `npx` can leave before the server it started, so the whole family is ended."""
    try:
        if process.stdin is not None:
            with contextlib.suppress(OSError):
                process.stdin.close()
        if not await _gone(process):
            family.terminate()
            if not await _gone(process):
                family.stop()
                await _gone(process)
    finally:
        family.stop()


async def _spawn_and_init(
    command: str,
    args: Sequence[str],
    env: Mapping[str, str],
    *,
    server: str,
    strict: bool,
) -> tuple[asyncio.subprocess.Process, Family]:
    cleaned, clean_args, clean_env = validate_command(command, args, env)
    check_research()
    child_env = _child_env(clean_env)
    executable = cleaned
    if sys.platform == "win32":
        resolved = shutil.which(cleaned, path=child_env.get("PATH"))
        if resolved is not None:
            executable = resolved
    try:
        process, family = await process_families.start_async(
            [executable, *clean_args],
            env=child_env,
            options=process_families.SpawnOptions(
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=_MAX_LINE_BYTES,
            ),
        )
    except FileNotFoundError as error:
        raise ProviderError("failed", f"Command not found: {cleaned}") from error
    except OSError as error:
        raise ProviderError("failed", f"Could not start {server}: {error}") from error
    try:
        with contextlib.suppress(OSError):
            family.end_with_engine()
        await _send(
            process,
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": mcp.PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "Atlas", "version": "1"},
                },
            },
        )
        result = await _read_response(process, 1, server)
        if strict and not isinstance(result.get("capabilities"), dict):
            raise ProviderError("failed", f"{server} did not return valid MCP capabilities.")
        await _send(process, {"jsonrpc": "2.0", "method": "notifications/initialized"})
        return process, family
    except BaseException:
        await _close(process, family)
        raise


async def list_tools(
    command: str,
    args: Sequence[str],
    env: Mapping[str, str],
    *,
    server: str,
    strict: bool = True,
) -> list[mcp.McpTool]:
    """Start the local stdio MCP server, list all its tools, and shut it down cleanly."""
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            process, family = await _spawn_and_init(
                command, args, env, server=server, strict=strict
            )
            try:
                tools: list[mcp.McpTool] = []
                cursor: object = None
                for page in range(mcp.MOST_PAGES):
                    params: dict[str, Any] = {"cursor": cursor} if isinstance(cursor, str) else {}
                    request_id = 2 + page
                    await _send(
                        process,
                        {
                            "jsonrpc": "2.0",
                            "id": request_id,
                            "method": "tools/list",
                            "params": params,
                        },
                    )
                    result = await _read_response(process, request_id, server)
                    if strict and not isinstance(result.get("tools"), list):
                        raise ProviderError("failed", "The MCP server did not return a tools list.")
                    listed = cast(list[object], result.get("tools") or [])
                    if strict and not all(mcp.valid_definition(t) for t in listed):
                        raise ProviderError(
                            "failed", "The MCP server returned malformed tool definitions."
                        )
                    tools += [tool for tool in map(mcp.parse_tool, listed) if tool is not None]
                    cursor = result.get("nextCursor")
                    if not isinstance(cursor, str) or not cursor:
                        return tools
                raise ProviderError("failed", f"{server} lists more tools than Atlas reads.")
            finally:
                await _close(process, family)
    except TimeoutError as error:
        raise ProviderError("failed", f"{server} timed out while listing tools.") from error


async def call_tool_result(
    command: str,
    args: Sequence[str],
    env: Mapping[str, str],
    tool: str,
    arguments: dict[str, Any],
    *,
    server: str,
    strict: bool = True,
) -> dict[str, Any]:
    """Run one tool call on a local stdio MCP server and return its raw CallToolResult."""
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            process, family = await _spawn_and_init(
                command, args, env, server=server, strict=strict
            )
            try:
                await _send(
                    process,
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {"name": tool, "arguments": arguments},
                    },
                )
                result = await _read_response(process, 2, server)
                if strict and not mcp.valid_tool_result(result):
                    raise ProviderError("failed", f"{server} returned a malformed MCP tool result.")
                return result
            finally:
                await _close(process, family)
    except TimeoutError as error:
        raise ProviderError("failed", f"{server} timed out while running {tool}.") from error
