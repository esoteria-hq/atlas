"""The user's own Codex as Atlas talks to it: `codex app-server`, JSON-RPC 2.0 over its stdin and
stdout, one JSON message a line
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-chatgpt-subscription.md)."""

import asyncio
import itertools
import json
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Protocol, cast

from atlas.store.sessions import JsonObject

logger = logging.getLogger(__name__)

# A line of Codex's can carry a whole turn's items; asyncio's own limit is 64 KiB.
_LONGEST_LINE = 64 * 1024 * 1024
_CLOSING_SECONDS = 3.0
# JSON-RPC's code for a method the other side doesn't answer.
NOT_ANSWERED = -32601


class AppServer(Protocol):
    """A running `codex app-server`: a message sent, the next one it writes (None once it has
    ended), and closing it, which ends the program."""

    async def send(self, message: JsonObject) -> None: ...

    async def receive(self) -> JsonObject | None: ...

    async def close(self) -> None: ...


type Start = Callable[[list[str], dict[str, str], Path], Awaitable[AppServer]]


class CodexBroke(Exception):
    """Codex ended, or refused what Atlas asked it; the message says which, never the user's
    words."""


class _Process:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self._process = process

    async def send(self, message: JsonObject) -> None:
        stdin = self._process.stdin
        assert stdin is not None
        try:
            stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode())
            await stdin.drain()
        except OSError as error:
            raise CodexBroke("Codex ended before Atlas finished writing to it") from error

    async def receive(self) -> JsonObject | None:
        stdout = self._process.stdout
        assert stdout is not None
        while line := await stdout.readline():
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                logger.warning("Codex wrote a line that isn't JSON")
                continue
            if isinstance(message, dict):
                return cast(JsonObject, message)
        return None

    async def close(self) -> None:
        process = self._process
        if process.stdin is not None and not process.stdin.is_closing():
            process.stdin.close()
        with suppress(ProcessLookupError):
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), _CLOSING_SECONDS)
        except TimeoutError:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


async def _program(argv: list[str], env: dict[str, str], cwd: Path) -> AppServer:
    process = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=env,
        cwd=cwd,
        limit=_LONGEST_LINE,
    )
    return _Process(process)


_start: list[Start] = [_program]


def use_server(start: Start | None) -> None:
    """Start every later Codex with `start`; None: the user's own program."""
    _start[0] = start or _program


async def start(argv: list[str], env: dict[str, str], cwd: Path) -> AppServer:
    """Codex started as `argv` with only `env` and in `cwd`. Raises OSError when the program can't
    be started."""
    return await _start[0](argv, env, cwd)


class Connection:
    """One conversation with a running Codex. Not safe to share between tasks."""

    def __init__(self, server: AppServer) -> None:
        self._server = server
        self._ids = itertools.count(1)
        self._waiting: deque[JsonObject | None] = deque()
        self._reading: asyncio.Task[JsonObject | None] | None = None

    async def _receive(self) -> JsonObject | None:
        if self._reading is not None:
            task, self._reading = self._reading, None
            return await task
        return await self._server.receive()

    async def cancel_pending(self) -> None:
        """Cancel any buffered receive task before closing the connection."""
        if self._reading is None:
            return
        task, self._reading = self._reading, None
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    async def request(self, method: str, params: JsonObject) -> JsonObject:
        """Codex's answer to `method`; the messages before it wait for `next`. Raises CodexBroke
        when Codex refuses it or ends first."""
        asked = next(self._ids)
        await self._server.send({"jsonrpc": "2.0", "id": asked, "method": method, "params": params})
        while True:
            message = await self._receive()
            if message is None:
                raise CodexBroke(f"Codex ended before it answered {method}")
            if message.get("id") == asked and "method" not in message:
                if "error" in message:
                    raise CodexBroke(f"Codex refused {method}: {_said(message['error'])}")
                result = message.get("result")
                return cast(JsonObject, result) if isinstance(result, dict) else {}
            self._waiting.append(message)

    async def ask(self, method: str, params: JsonObject) -> None:
        """Ask `method` without waiting for its answer, which `next` passes over."""
        await self._server.send(
            {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        )

    async def notify(self, method: str, params: JsonObject | None = None) -> None:
        message: JsonObject = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        await self._server.send(message)

    async def answer(self, request_id: object, result: JsonObject) -> None:
        await self._server.send({"jsonrpc": "2.0", "id": request_id, "result": result})

    async def refuse(self, request_id: object, words: str) -> None:
        await self._server.send(
            {"jsonrpc": "2.0", "id": request_id, "error": {"code": NOT_ANSWERED, "message": words}}
        )

    def has_waiting(self) -> bool:
        """True when unsolicited notifications or server requests remain buffered."""
        return bool(self._waiting)

    def push_back(self, message: JsonObject | None) -> None:
        """Put a peeked notification or EOF marker back at the head of the queue."""
        self._waiting.appendleft(message)

    async def next(self) -> JsonObject | None:
        """The next notification or request from Codex, in order; None once it has ended."""
        while True:
            message = self._waiting.popleft() if self._waiting else await self._receive()
            if message is None or "method" in message:
                return message

    async def next_within(self, wait: float) -> tuple[bool, JsonObject | None]:
        """Wait up to `wait` seconds for the next notification or request without dropping
        the pending read on timeout."""
        while True:
            if self._waiting:
                message = self._waiting.popleft()
                if message is None or "method" in message:
                    return True, message
                continue
            if self._reading is None:
                self._reading = asyncio.create_task(self._server.receive())
            done, _ = await asyncio.wait({self._reading}, timeout=wait)
            if not done:
                return False, None
            task, self._reading = self._reading, None
            message = task.result()
            if message is None or "method" in message:
                return True, message


def _said(error: object) -> str:
    return str(cast(JsonObject, error).get("message", "")) if isinstance(error, dict) else ""
