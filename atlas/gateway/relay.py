"""Standalone HTTPS-to-WebSocket webhook relay server for self-hosted Atlas engines.

Holds zero OAuth tokens or provider secrets. Authenticated self-hosted Atlas engines connect
outbound to `/ws/relay`, claim `(provider, route)` doors, and receive raw signed webhook HTTP
frames forwarded from `POST /events/{provider}/{route}` (and WhatsApp `GET` challenges).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import json
import logging
import uuid
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect
from starlette.middleware.gzip import GZipMiddleware

from atlas import bearer, source_event_route

logger = logging.getLogger(__name__)

_FORWARD_TIMEOUT = 15.0
_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
        "host",
        "content-length",
    }
)


@dataclass(frozen=True)
class RelayConfig:
    public_url: str
    tokens: dict[str, str]
    gmail_topic: str | None = None
    gmail_service_account: str | None = None
    gmail_door: str | None = None
    slack_door: str | None = None
    forward_timeout: float = _FORWARD_TIMEOUT

    def __post_init__(self) -> None:
        normalized = _valid_https_origin(self.public_url)
        if normalized is None:
            raise ValueError("public_url must be a plain https:// origin with no path or query.")
        object.__setattr__(self, "public_url", normalized)
        if not self.tokens:
            raise ValueError("At least one relay bearer token is required.")


def _valid_https_origin(value: str) -> str | None:
    trimmed = value.strip().rstrip("/")
    parsed = urlsplit(trimmed)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        return None
    return trimmed


def parse_tokens(*, single: str | None, raw_map: str | None) -> dict[str, str]:
    """Parse relay tokens from `--token` (single tenant) or `--tokens` (JSON object `{token:
    tenant}` or comma-separated `tenant:token` pairs)."""
    tokens: dict[str, str] = {}
    if raw_map and raw_map.strip():
        stripped = raw_map.strip()
        if stripped.startswith("{"):
            loaded = json.loads(stripped)
            if not isinstance(loaded, dict):
                raise ValueError("ATLAS_RELAY_TOKENS JSON must be an object mapping token to name.")
            for tok, tenant in cast(dict[object, object], loaded).items():
                if (
                    isinstance(tok, str)
                    and tok.strip()
                    and isinstance(tenant, str)
                    and tenant.strip()
                ):
                    tokens[tok.strip()] = tenant.strip()
        else:
            for item in stripped.split(","):
                tenant, sep, tok = item.partition(":")
                if sep and tenant.strip() and tok.strip():
                    tokens[tok.strip()] = tenant.strip()
    if single and single.strip():
        tokens[single.strip()] = "default"
    if not tokens:
        raise ValueError("Provide --token / ATLAS_RELAY_TOKEN or --tokens / ATLAS_RELAY_TOKENS.")
    return tokens


@dataclass(frozen=True)
class _Claim:
    tenant_id: str
    connection_id: str


class _RelayState:
    def __init__(self, cfg: RelayConfig) -> None:
        self.cfg = cfg
        self._digests: tuple[tuple[str, str], ...] = tuple(
            (bearer.token_digest(tok), tenant) for tok, tenant in cfg.tokens.items()
        )
        self.sockets: dict[str, WebSocket] = {}
        self.claims: dict[tuple[str, str], _Claim] = {}
        self.pending: dict[str, tuple[str, asyncio.Future[dict[str, Any]]]] = {}

    def authenticate(self, presented: str | None) -> str | None:
        if not presented:
            return None
        digest = bearer.token_digest(presented)
        matched: str | None = None
        for expected, tenant in self._digests:
            if hmac.compare_digest(digest, expected):
                matched = tenant
        return matched

    def hello_frame(self) -> dict[str, Any]:
        frame: dict[str, Any] = {"type": "hello", "public_url": self.cfg.public_url}
        if self.cfg.gmail_topic:
            frame["gmail_topic"] = self.cfg.gmail_topic
        if self.cfg.gmail_service_account:
            frame["gmail_service_account"] = self.cfg.gmail_service_account
        if self.cfg.gmail_door:
            frame["gmail_door"] = self.cfg.gmail_door
        if self.cfg.slack_door:
            frame["slack_door"] = self.cfg.slack_door
        return frame

    def register(
        self, tenant_id: str, provider: str, route: str, connection_id: str
    ) -> dict[str, Any]:
        if provider not in source_event_route.PROVIDERS or not source_event_route.ROUTE.fullmatch(
            route
        ):
            return {"ok": False, "error": "Unsupported provider or malformed route."}
        if not connection_id:
            return {"ok": False, "error": "Missing connection_id."}
        key = (provider, route)
        existing = self.claims.get(key)
        if existing is not None and existing.tenant_id != tenant_id:
            return {
                "ok": False,
                "held_elsewhere": True,
                "error": "This webhook route is held by another Atlas instance.",
            }
        self.claims[key] = _Claim(tenant_id, connection_id)
        return {
            "ok": True,
            "callback_url": f"{self.cfg.public_url}/events/{provider}/{route}",
        }

    def forget(self, tenant_id: str, connection_id: str) -> dict[str, Any]:
        for key, claim in list(self.claims.items()):
            if claim.tenant_id == tenant_id and claim.connection_id == connection_id:
                del self.claims[key]
        return {"ok": True}

    def disconnect(self, tenant_id: str, ws: WebSocket) -> None:
        if self.sockets.get(tenant_id) is ws:
            del self.sockets[tenant_id]
            for req_id, (owner, future) in list(self.pending.items()):
                if owner == tenant_id:
                    self.pending.pop(req_id, None)
                    if not future.done():
                        future.set_exception(ConnectionError("Relay client disconnected"))

    def resolve_http(self, tenant_id: str, frame: dict[str, Any]) -> None:
        req_id = str(frame.get("id") or "")
        entry = self.pending.get(req_id)
        if entry is None or entry[0] != tenant_id:
            return
        self.pending.pop(req_id, None)
        if not entry[1].done():
            entry[1].set_result(frame)


def _clean_headers(headers: list[tuple[str, str]]) -> list[list[str]]:
    return [[k, v] for k, v in headers if k.lower() not in _HOP_HEADERS]


def _reply_from_frame(frame: dict[str, Any]) -> Response:
    status = int(frame.get("status") or 502)
    try:
        body = base64.b64decode(str(frame.get("body_b64") or ""), validate=True)
    except (ValueError, binascii.Error):
        return Response(content=b"bad relay response", status_code=502)
    raw_headers = cast(list[list[str]], frame.get("headers") or [])
    headers = {
        str(pair[0]): str(pair[1])
        for pair in raw_headers
        if len(pair) == 2 and str(pair[0]).lower() not in _HOP_HEADERS
    }
    return Response(content=body, status_code=status, headers=headers)


async def _handle_rpc(
    state: _RelayState, tenant_id: str, ws: WebSocket, frame: dict[str, Any]
) -> None:
    req_id = str(frame.get("id") or "")
    op = str(frame.get("op") or "")
    if op == "register":
        answer = state.register(
            tenant_id,
            str(frame.get("provider") or ""),
            str(frame.get("route") or ""),
            str(frame.get("connection_id") or ""),
        )
    elif op == "forget":
        answer = state.forget(tenant_id, str(frame.get("connection_id") or ""))
    else:
        answer = {"ok": False, "error": f"Unknown relay op: {op}"}
    await ws.send_text(
        json.dumps({"type": "rpc_result", "id": req_id, **answer}, separators=(",", ":"))
    )


def create_app(cfg: RelayConfig) -> FastAPI:
    """Build the FastAPI webhook relay app for Esoteria or self-hosted VPS deployment."""
    app = FastAPI(title="Atlas Webhook Relay", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(GZipMiddleware, minimum_size=500)
    state = _RelayState(cfg)

    @app.get("/health")
    async def health() -> dict[str, object]:
        return {
            "ok": True,
            "connected_tenants": len(state.sockets),
            "routes": len(state.claims),
        }

    @app.websocket("/ws/relay")
    async def ws_relay(ws: WebSocket) -> None:
        tenant_id = state.authenticate(bearer.presented_token(ws.scope))
        if tenant_id is None:
            await ws.close(code=4401)
            return
        await ws.accept()
        previous = state.sockets.get(tenant_id)
        state.sockets[tenant_id] = ws
        if previous is not None and previous is not ws:
            with suppress(OSError, RuntimeError, WebSocketDisconnect):
                await previous.close(code=4000)
        try:
            await ws.send_text(json.dumps(state.hello_frame(), separators=(",", ":")))
            while True:
                raw = await ws.receive_text()
                try:
                    frame = cast(dict[str, Any], json.loads(raw))
                except ValueError:
                    continue
                kind = frame.get("type")
                if kind == "rpc":
                    await _handle_rpc(state, tenant_id, ws, frame)
                elif kind == "http_response":
                    state.resolve_http(tenant_id, frame)
        except WebSocketDisconnect:
            pass
        finally:
            state.disconnect(tenant_id, ws)

    @app.api_route("/events/{provider}/{route}", methods=["POST", "GET"])
    async def forward_event(provider: str, route: str, request: Request) -> Response:
        matched = source_event_route.route_of(request.scope)
        if matched is None:
            return Response(content=b"forbidden", status_code=403)
        claim = state.claims.get(matched)
        if claim is None:
            return Response(content=b"not found", status_code=404)
        body = await request.body()
        if len(body) > source_event_route.MOST_BYTES:
            return Response(content=b"payload too large", status_code=413)
        ws = state.sockets.get(claim.tenant_id)
        if ws is None:
            return Response(content=b"relay client offline", status_code=503)
        req_id = uuid.uuid4().hex
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        state.pending[req_id] = (claim.tenant_id, future)
        frame = {
            "type": "http_request",
            "id": req_id,
            "method": request.method.upper(),
            "path": request.url.path,
            "query": request.url.query,
            "headers": _clean_headers(list(request.headers.items())),
            "body_b64": base64.b64encode(body).decode(),
        }
        try:
            await ws.send_text(json.dumps(frame, separators=(",", ":")))
            reply = await asyncio.wait_for(future, timeout=cfg.forward_timeout)
        except TimeoutError:
            state.pending.pop(req_id, None)
            return Response(content=b"relay timeout", status_code=504)
        except (ConnectionError, WebSocketDisconnect, RuntimeError):
            state.pending.pop(req_id, None)
            return Response(content=b"relay client offline", status_code=503)
        return _reply_from_frame(reply)

    return app
