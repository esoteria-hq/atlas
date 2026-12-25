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
from collections.abc import AsyncGenerator, Generator, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, cast

from atlas import config, process_families
from atlas.authority import check_research
from atlas.integrations import mcp
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object
from atlas.process_families import Family

_MAX_LINE_BYTES = 2 * 1024 * 1024
_TIMEOUT_SECONDS = 20.0
LOOK_SECONDS = 30.0
_PING_SECONDS = 1.0
_MOST_IDLE = 4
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


type _Command = tuple[str, tuple[str, ...], tuple[tuple[str, str], ...]]


@dataclass(eq=False)
class _Running:
    """A started server, given one request at a time."""

    process: asyncio.subprocess.Process
    family: Family
    last_id: int = 1

    async def ask(self, method: str, params: dict[str, Any], server: str) -> dict[str, Any]:
        self.last_id += 1
        await _send(
            self.process,
            {"jsonrpc": "2.0", "id": self.last_id, "method": method, "params": params},
        )
        return await _read_response(self.process, self.last_id, server)

    async def logs_dropped(self) -> None:
        """Drop what it logged, so a server that logs a lot never fills its pipe."""
        assert self.process.stderr is not None
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(0):
                while await self.process.stderr.read(65536):
                    pass


@dataclass(eq=False)
class _Idle:
    session_id: str | None
    command: _Command
    running: _Running
    looked_at: bool = False


class KeptServers:
    """The local servers one engine keeps between the calls of a chat's turn. A server is lent to
    one call at a time and only within its chat, so no state passes to another chat; a second call
    meanwhile starts its own. No idle server is there while another of its command starts, as some
    hold a file or port only one may."""

    def __init__(self) -> None:
        self._idle: list[_Idle] = []
        self._closing: dict[asyncio.Future[None], _Command] = {}
        # Commands that left a ping unanswered: started for every call from then on.
        self._unfit: set[_Command] = set()

    async def take(self, session_id: str | None, command: _Command, server: str) -> _Running | None:
        """The chat's idle server, once it answered a ping: a call is only ever sent to a server
        that is there to answer it. None when there is none, every idle one of its command gone."""
        found = next(
            (i for i in self._idle if (i.session_id, i.command) == (session_id, command)), None
        )
        if found is not None:
            self._idle.remove(found)
            running, fit = found.running, False
            try:
                await running.logs_dropped()
                async with asyncio.timeout(_PING_SECONDS):
                    await running.ask("ping", {}, server)
                fit = True
                return running
            except TimeoutError:
                self._unfit.add(command)
            except (ProviderError, OSError):
                pass
            finally:
                if not fit:
                    await self._close_each([(command, running)])
        while True:
            if idle := [i for i in self._idle if i.command == command]:
                await self._close_idle(idle)
            elif leaving := [gone for gone, each in self._closing.items() if each == command]:
                await asyncio.wait(leaving)
            else:
                return None

    def keep(self, session_id: str | None, command: _Command, running: _Running) -> bool:
        """Whether the server was kept; else its caller closes it."""
        if session_id is None:
            return False
        mine = [i.command for i in self._idle if i.session_id == session_id]
        if command in self._unfit or command in mine or len(mine) >= _MOST_IDLE:
            return False
        self._idle.append(_Idle(session_id, command, running))
        return True

    async def _close_each(self, ending: list[tuple[_Command, _Running]]) -> None:
        gone = {asyncio.get_running_loop().create_future(): command for command, _ in ending}
        self._closing |= gone
        try:
            await asyncio.gather(*(_close(r.process, r.family) for _, r in ending))
        finally:
            for (_, running), left in zip(ending, gone, strict=True):
                running.family.stop()
                del self._closing[left]
                left.set_result(None)

    async def _close_idle(self, ending: list[_Idle]) -> None:
        self._idle = [i for i in self._idle if i not in ending]
        await self._close_each([(i.command, i.running) for i in ending])

    async def turn_ended(self, session_id: str) -> None:
        await self._close_idle([i for i in self._idle if i.session_id == session_id])

    async def close_unused(self) -> None:
        """Close the servers no call took since the last look, `LOOK_SECONDS` ago."""
        unused = [i for i in self._idle if i.looked_at]
        for idle in self._idle:
            idle.looked_at = True
        await self._close_idle(unused)

    async def close(self) -> None:
        await self._close_idle(self._idle)


_lender: ContextVar[tuple[KeptServers, str | None] | None] = ContextVar(
    "mcp_server_lender", default=None
)


@contextlib.contextmanager
def keeping(servers: KeptServers, session_id: str | None) -> Generator[None]:
    """The calls within use the servers kept for the chat, and keep theirs for its next call. With
    no chat, each starts its own and keeps none."""
    token = _lender.set((servers, session_id))
    try:
        yield
    finally:
        _lender.reset(token)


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


async def _spawn_and_init(to_run: _Command, *, server: str, strict: bool) -> _Running:
    command, args, env = to_run
    child_env = _child_env(dict(env))
    executable = command
    if sys.platform == "win32":
        resolved = shutil.which(command, path=child_env.get("PATH"))
        if resolved is not None:
            executable = resolved
    try:
        process, family = await process_families.start_async(
            [executable, *args],
            env=child_env,
            options=process_families.SpawnOptions(
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=_MAX_LINE_BYTES,
            ),
        )
    except FileNotFoundError as error:
        raise ProviderError("failed", f"Command not found: {command}") from error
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
        return _Running(process, family)
    except BaseException:
        await _close(process, family)
        raise


def _checked(command: str, args: Sequence[str], env: Mapping[str, str]) -> _Command:
    cleaned, clean_args, clean_env = validate_command(command, args, env)
    return cleaned, clean_args, tuple(clean_env.items())


@contextlib.asynccontextmanager
async def _serving(
    to_run: _Command, *, server: str, strict: bool, doing: str
) -> AsyncGenerator[_Running]:
    """A server for one request: the one kept for the chat, else one started now. Only a server
    whose request went well is kept."""
    check_research()
    lender = _lender.get()
    running = await lender[0].take(lender[1], to_run, server) if lender is not None else None
    try:
        async with asyncio.timeout(_TIMEOUT_SECONDS):
            if running is None:
                running = await _spawn_and_init(to_run, server=server, strict=strict)
            stays = False
            try:
                yield running
                stays = lender is not None and lender[0].keep(lender[1], to_run, running)
            finally:
                if not stays:
                    await _close(running.process, running.family)
    except TimeoutError as error:
        raise ProviderError("failed", f"{server} timed out while {doing}.") from error


async def list_tools(
    command: str,
    args: Sequence[str],
    env: Mapping[str, str],
    *,
    server: str,
    strict: bool = True,
) -> list[mcp.McpTool]:
    """List all the tools of the local stdio MCP server."""
    async with _serving(
        _checked(command, args, env), server=server, strict=strict, doing="listing tools"
    ) as running:
        tools: list[mcp.McpTool] = []
        cursor: object = None
        for _ in range(mcp.MOST_PAGES):
            params: dict[str, Any] = {"cursor": cursor} if isinstance(cursor, str) else {}
            result = await running.ask("tools/list", params, server)
            if strict and not isinstance(result.get("tools"), list):
                raise ProviderError("failed", "The MCP server did not return a tools list.")
            listed = cast(list[object], result.get("tools") or [])
            if strict and not all(mcp.valid_definition(t) for t in listed):
                raise ProviderError("failed", "The MCP server returned malformed tool definitions.")
            tools += [tool for tool in map(mcp.parse_tool, listed) if tool is not None]
            cursor = result.get("nextCursor")
            if not isinstance(cursor, str) or not cursor:
                return tools
        raise ProviderError("failed", f"{server} lists more tools than Atlas reads.")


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
    async with _serving(
        _checked(command, args, env), server=server, strict=strict, doing=f"running {tool}"
    ) as running:
        result = await running.ask("tools/call", {"name": tool, "arguments": arguments}, server)
        if strict and not mcp.valid_tool_result(result):
            raise ProviderError("failed", f"{server} returned a malformed MCP tool result.")
        return result
