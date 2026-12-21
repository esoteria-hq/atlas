"""Authenticated JSON-RPC 2.0 WebSocket client for `atlas code` over `/ws`."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urlsplit, urlunsplit

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed

from atlas import paths

type JsonObject = dict[str, Any]
type SessionEventKind = Literal[
    "message.delta",
    "message.sent_delta",
    "message.sent",
    "reasoning.thought",
    "tool.start",
    "tool.output_delta",
    "tool.complete",
    "approval.request",
    "message.complete",
    "other",
]

_KNOWN_EVENTS: frozenset[str] = frozenset(
    {
        "message.delta",
        "message.sent_delta",
        "message.sent",
        "reasoning.thought",
        "tool.start",
        "tool.output_delta",
        "tool.complete",
        "approval.request",
        "message.complete",
    }
)
_CONNECT_CODE_PREFIX = "atlas1_"
_MAX_WS_BYTES = 16 * 1024 * 1024
_RPC_TIMEOUT_S = 120.0


class RpcCallError(RuntimeError):
    """Engine returned a JSON-RPC error frame."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CliTarget:
    """Resolved Atlas engine HTTP base URL and bearer token for `atlas code`."""

    server_url: str
    token: str = field(repr=False)


@dataclass(frozen=True)
class SessionEvent:
    """One pushed WebSocket session event (`method == "event"`)."""

    type: SessionEventKind
    session_id: str
    seq: int
    payload: JsonObject


def _decode_connect_code(raw: str) -> tuple[str, str]:
    trimmed = raw.strip()
    if not trimmed.startswith(_CONNECT_CODE_PREFIX):
        raise ValueError("Connect code must start with 'atlas1_'.")
    encoded = trimmed.removeprefix(_CONNECT_CODE_PREFIX)
    padding = "=" * (-len(encoded) % 4)
    try:
        decoded = base64.urlsafe_b64decode(encoded + padding).decode("utf-8")
        parsed: object = json.loads(decoded)
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError("Connect code is malformed.") from error
    if not isinstance(parsed, dict):
        raise ValueError("Connect code payload must be a JSON object.")
    fields = cast(JsonObject, parsed)
    raw_url = fields.get("server_url")
    raw_token = fields.get("token")
    if not isinstance(raw_url, str) or not isinstance(raw_token, str) or not raw_token.strip():
        raise ValueError("Connect code is missing server_url or token.")
    parts = urlsplit(raw_url.strip())
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise ValueError(f"Connect code contains invalid server_url {raw_url!r}.")
    return f"{parts.scheme.lower()}://{parts.netloc}{parts.path}".rstrip("/"), raw_token.strip()


def ws_url(server_url: str) -> str:
    """Convert an engine `http(s)://...` base URL into its `/ws` WebSocket URL."""
    parts = urlsplit(server_url.strip())
    scheme = parts.scheme.lower()
    if scheme == "https":
        ws_scheme = "wss"
    elif scheme == "http":
        ws_scheme = "ws"
    elif scheme in ("ws", "wss"):
        ws_scheme = scheme
    else:
        raise ValueError(f"Unsupported engine URL scheme: {server_url!r}")
    if not parts.netloc:
        raise ValueError(f"Engine URL has no host: {server_url!r}")
    base_path = parts.path.rstrip("/")
    path = base_path if base_path.endswith("/ws") else f"{base_path}/ws"
    return urlunsplit((ws_scheme, parts.netloc, path, "", ""))


def _read_client_json(path: Path | None = None) -> CliTarget | None:
    """Read `(server_url, token)` from `~/.atlas/client.json`, or None when absent/invalid."""
    target = path or paths.client_file()
    if not target.is_file():
        return None
    try:
        raw: object = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    data = cast(JsonObject, raw)
    server_url = data.get("server_url")
    token = data.get("token")
    if (
        not isinstance(server_url, str)
        or not server_url.strip()
        or not isinstance(token, str)
        or not token.strip()
    ):
        return None
    return CliTarget(server_url=server_url.strip().rstrip("/"), token=token.strip())


def resolve_target(
    *,
    connect_code: str | None = None,
    server_url: str | None = None,
    token: str | None = None,
    client_json_path: Path | None = None,
) -> CliTarget:
    """Resolve engine address & token from CLI flags, env vars, or `~/.atlas/client.json`."""
    code = (connect_code or os.environ.get("ATLAS_CONNECT_CODE") or "").strip()
    if code:
        url, tok = _decode_connect_code(code)
        return CliTarget(server_url=url, token=tok)

    raw_url = (server_url or os.environ.get("ATLAS_SERVER") or "").strip()
    raw_token = (token or os.environ.get("ATLAS_TOKEN") or "").strip()
    saved = _read_client_json(client_json_path)

    final_url = (raw_url or (saved.server_url if saved else "")).rstrip("/")
    final_token = raw_token or (saved.token if saved else "")
    if not final_url or not final_token:
        raise ValueError(
            "Atlas is not configured on this computer yet. Start Atlas (`atlas serve` or the "
            "Atlas app), run `atlas setup`, or pass `--connect-code` / `--server` + `--token`."
        )
    return CliTarget(server_url=final_url, token=final_token)


class AtlasWsClient:
    """JSON-RPC 2.0 WebSocket client with sequential framing and buffered session events."""

    def __init__(self, target: CliTarget) -> None:
        self._target = target
        self._ws: ClientConnection | None = None
        self._next_id = 1
        self._buffered_events: deque[SessionEvent] = deque()
        self._replies: dict[int, JsonObject | RpcCallError] = {}

    async def __aenter__(self) -> AtlasWsClient:
        url = ws_url(self._target.server_url)
        headers = {"Authorization": f"Bearer {self._target.token}"}
        self._ws = await connect(url, additional_headers=headers, max_size=_MAX_WS_BYTES)
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def close(self) -> None:
        if self._ws is not None:
            with contextlib.suppress(OSError, ConnectionClosed):
                await self._ws.close()
        self._ws = None

    async def call(
        self,
        method: str,
        params: JsonObject | None = None,
        *,
        keyed: bool = False,
        wait_seconds: float = _RPC_TIMEOUT_S,
    ) -> JsonObject:
        """Send one JSON-RPC 2.0 request and await its result, buffering pushed events."""
        if self._ws is None:
            raise ConnectionError("Not connected to Atlas engine.")
        req_id = self._next_id
        self._next_id += 1
        body: JsonObject = dict(params or {})
        if keyed and "request_key" not in body:
            body["request_key"] = uuid.uuid4().hex
        frame = json.dumps(
            {"jsonrpc": "2.0", "id": req_id, "method": method, "params": body},
            ensure_ascii=False,
        )
        await self._ws.send(frame)
        async with asyncio.timeout(wait_seconds):
            while req_id not in self._replies:
                if not await self._receive_one():
                    raise ConnectionError("Atlas connection closed before RPC answer arrived.")
        reply = self._replies.pop(req_id)
        if isinstance(reply, RpcCallError):
            raise reply
        return reply

    async def next_event(self) -> SessionEvent | None:
        """Return the next buffered or live pushed session event, or None when closed."""
        while not self._buffered_events:
            if not await self._receive_one():
                return None
        return self._buffered_events.popleft()

    async def _receive_one(self) -> bool:
        if self._ws is None:
            return False
        try:
            raw = await self._ws.recv()
        except (ConnectionClosed, OSError):
            return False
        if isinstance(raw, str):
            self._dispatch_frame(raw)
        return True

    def _dispatch_frame(self, raw: str) -> None:
        try:
            parsed: object = json.loads(raw)
        except ValueError:
            return
        if not isinstance(parsed, dict):
            return
        frame = cast(JsonObject, parsed)
        if frame.get("method") == "event":
            self._handle_event(frame.get("params"))
            return
        req_id = frame.get("id")
        if not isinstance(req_id, int):
            return
        if "error" in frame and isinstance(frame["error"], dict):
            err = cast(JsonObject, frame["error"])
            self._replies[req_id] = RpcCallError(
                int(err.get("code", -32603)), str(err.get("message", "RPC error"))
            )
            return
        result = frame.get("result")
        self._replies[req_id] = cast(JsonObject, result) if isinstance(result, dict) else {}

    def _handle_event(self, raw_params: object) -> None:
        if not isinstance(raw_params, dict):
            return
        params = cast(JsonObject, raw_params)
        event_type = params.get("type")
        session_id = params.get("session_id")
        payload = params.get("payload")
        if not isinstance(event_type, str) or not isinstance(session_id, str):
            return
        seq_val = params.get("seq", 0)
        seq = seq_val if isinstance(seq_val, int) else 0
        kind: SessionEventKind = (
            cast(SessionEventKind, event_type) if event_type in _KNOWN_EVENTS else "other"
        )
        self._buffered_events.append(
            SessionEvent(
                type=kind,
                session_id=session_id,
                seq=seq,
                payload=cast(JsonObject, payload) if isinstance(payload, dict) else {},
            )
        )
