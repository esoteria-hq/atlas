"""Outbound WebSocket RelayBroker for self-hosted engines behind home Wi-Fi or NAT.

OAuth tokens never leave this engine: vendor identity lookups run locally (`webhook_identity`),
while the relay holds only opaque `(provider, route)` claims and forwards raw signed webhook
HTTP frames over the outbound WebSocket into this engine's allowlisted `/events/...` routes.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from typing import Any, cast

import httpx
import websockets
from websockets.asyncio.client import ClientConnection

from atlas import config, model_relay_route, source_event_route
from atlas.integrations import webhook_config, webhook_identity
from atlas.integrations.route_broker import (
    GitHubRoute,
    GmailRoute,
    HeldElsewhere,
    LinearRoute,
    NotRouted,
    RouteBroker,
    SlackRoute,
)

logger = logging.getLogger(__name__)

_RPC_TIMEOUT = 30.0
_FORWARD_TIMEOUT = 10.0


@dataclass(frozen=True)
class RelayHttpRequest:
    method: str
    path: str
    query: str
    headers: tuple[tuple[str, str], ...]
    body: bytes


@dataclass(frozen=True)
class RelayHttpResponse:
    status: int
    headers: tuple[tuple[str, str], ...]
    body: bytes


type ForwardHttp = Callable[[RelayHttpRequest], Awaitable[RelayHttpResponse]]
type OnConnected = Callable[[], None]


class RelayBroker(RouteBroker):
    """Self-hosted RouteBroker backed by an outbound WebSocket to a public webhook relay."""

    def __init__(
        self,
        relay_url: str,
        token: str,
        *,
        gmail_topic: str | None = None,
        gmail_service_account: str | None = None,
        slack_route: str | None = None,
        http: httpx.AsyncClient | None = None,
        forward: ForwardHttp | None = None,
        on_connected: OnConnected | None = None,
        reconnect_min: float = 1.0,
        reconnect_max: float = 30.0,
    ) -> None:
        super().__init__()
        self._relay_url = webhook_config.valid_relay_url(relay_url)
        self._token = token.strip()
        self._config_gmail_topic = gmail_topic
        self._config_gmail_sa = gmail_service_account
        self._config_slack_route = slack_route
        self._http = http
        self._forward = forward
        self._on_connected = on_connected
        self._reconnect_min = reconnect_min
        self._reconnect_max = reconnect_max
        self._ws: ClientConnection | None = None
        self._ready = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._closed = False
        self._public_url: str | None = None
        self._gmail_topic: str | None = gmail_topic
        self._gmail_sa: str | None = gmail_service_account
        self._gmail_door: str | None = None
        self._slack_door: str | None = slack_route
        self._pending: dict[str, asyncio.Future[dict[str, Any]]] = {}
        self._claims: dict[str, list[tuple[str, str]]] = {}

    def present(self) -> bool:
        return bool(self._relay_url and self._token)

    @property
    def connected(self) -> bool:
        return self._ws is not None and self._ready.is_set()

    @property
    def public_url(self) -> str | None:
        return self._public_url

    def set_forwarder(self, forward: ForwardHttp) -> None:
        self._forward = forward

    def set_on_connected(self, callback: OnConnected) -> None:
        self._on_connected = callback

    @asynccontextmanager
    async def _client(self) -> AsyncGenerator[httpx.AsyncClient]:
        if self._http is not None:
            yield self._http
            return
        async with httpx.AsyncClient() as client:
            yield client

    async def run(self) -> None:
        """Maintain the outbound WebSocket relay connection until `close()` or cancellation."""
        if not self.present() or self._relay_url is None:
            return
        backoff = self._reconnect_min
        while not self._closed:
            try:
                async with websockets.connect(
                    self._relay_url,
                    additional_headers={"Authorization": f"Bearer {self._token}"},
                    ping_interval=20,
                    ping_timeout=20,
                    max_size=source_event_route.MOST_BYTES * 2,
                ) as ws:
                    backoff = self._reconnect_min
                    await self._session(ws)
            except asyncio.CancelledError:
                raise
            except (OSError, TimeoutError, websockets.WebSocketException) as error:
                if self._closed:
                    break
                logger.warning("Webhook relay disconnected (%s); reconnecting", error)
            finally:
                self._disconnect_state()
            if self._closed:
                break
            with suppress(TimeoutError):
                await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
            backoff = min(backoff * 2, self._reconnect_max)

    async def close(self) -> None:
        """Close the active relay socket and stop reconnecting."""
        self._closed = True
        self._stop_event.set()
        ws = self._ws
        self._disconnect_state()
        if ws is not None:
            with suppress(OSError, websockets.WebSocketException):
                await ws.close()

    def _disconnect_state(self) -> None:
        self._ws = None
        self._ready.clear()
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(NotRouted("The webhook relay connection closed."))
        self._pending.clear()

    async def _session(self, ws: ClientConnection) -> None:
        self._ws = ws
        async for raw in ws:
            if not isinstance(raw, str):
                continue
            try:
                frame = cast(dict[str, Any], json.loads(raw))
            except ValueError:
                continue
            kind = frame.get("type")
            if kind == "hello":
                await self._handle_hello(ws, frame)
            elif kind == "rpc_result":
                self._resolve_rpc(frame)
            elif kind == "http_request":
                await self._handle_http(ws, frame)

    async def _handle_hello(self, ws: ClientConnection, frame: dict[str, Any]) -> None:
        public_url = webhook_config.valid_https_origin(str(frame.get("public_url") or ""))
        if public_url is None:
            logger.warning("Webhook relay sent an invalid public_url in hello")
            await ws.close()
            return
        self._public_url = public_url
        self._gmail_topic = str(frame.get("gmail_topic") or "") or self._config_gmail_topic
        self._gmail_sa = str(frame.get("gmail_service_account") or "") or self._config_gmail_sa
        self._gmail_door = str(frame.get("gmail_door") or "") or None
        self._slack_door = str(frame.get("slack_door") or "") or self._config_slack_route
        for connection_id, pairs in list(self._claims.items()):
            for provider, route in pairs:
                await ws.send(
                    json.dumps(
                        {
                            "type": "rpc",
                            "id": uuid.uuid4().hex,
                            "op": "register",
                            "provider": provider,
                            "route": route,
                            "connection_id": connection_id,
                        }
                    )
                )
        self._ready.set()
        if self._on_connected is not None:
            self._on_connected()

    def _resolve_rpc(self, frame: dict[str, Any]) -> None:
        future = self._pending.pop(str(frame.get("id") or ""), None)
        if future is None or future.done():
            return
        if not frame.get("ok"):
            err = str(frame.get("error") or "The webhook relay refused this route.")
            cls = HeldElsewhere if frame.get("held_elsewhere") else NotRouted
            future.set_exception(cls(err))
            return
        future.set_result(frame)

    async def _handle_http(self, ws: ClientConnection, frame: dict[str, Any]) -> None:
        req_id = str(frame.get("id") or "")
        method = str(frame.get("method") or "POST").upper()
        path = str(frame.get("path") or "")
        query = str(frame.get("query") or "")
        if source_event_route.route_of({"type": "http", "method": method, "path": path}) is None:
            await self._send_http_response(ws, req_id, 403, (), b"forbidden")
            return
        try:
            body = base64.b64decode(str(frame.get("body_b64") or ""), validate=True)
        except (ValueError, binascii.Error):
            await self._send_http_response(ws, req_id, 400, (), b"invalid body")
            return
        if len(body) > source_event_route.MOST_BYTES:
            await self._send_http_response(ws, req_id, 413, (), b"payload too large")
            return
        if self._forward is None:
            await self._send_http_response(ws, req_id, 503, (), b"forwarder not ready")
            return
        raw_headers = cast(list[list[str]], frame.get("headers") or [])
        headers = tuple((str(pair[0]), str(pair[1])) for pair in raw_headers if len(pair) == 2)
        req = RelayHttpRequest(method, path, query, headers, body)
        try:
            resp = await asyncio.wait_for(self._forward(req), timeout=_FORWARD_TIMEOUT)
        except TimeoutError:
            await self._send_http_response(ws, req_id, 504, (), b"timeout")
            return
        except Exception:
            logger.exception("Webhook relay forward failed for %s %s", method, path)
            await self._send_http_response(ws, req_id, 502, (), b"forward failed")
            return
        await self._send_http_response(ws, req_id, resp.status, resp.headers, resp.body)

    async def _send_http_response(
        self,
        ws: ClientConnection,
        req_id: str,
        status: int,
        headers: tuple[tuple[str, str], ...],
        body: bytes,
    ) -> None:
        await ws.send(
            json.dumps(
                {
                    "type": "http_response",
                    "id": req_id,
                    "status": status,
                    "headers": [[k, v] for k, v in headers],
                    "body_b64": base64.b64encode(body).decode(),
                }
            )
        )

    async def _rpc(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            await asyncio.wait_for(self._ready.wait(), timeout=5.0)
        except TimeoutError as error:
            raise NotRouted("The webhook relay isn't connected yet.") from error
        ws = self._ws
        if ws is None:
            raise NotRouted("The webhook relay isn't connected.")
        req_id = uuid.uuid4().hex
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[req_id] = future
        try:
            await ws.send(json.dumps({"type": "rpc", "id": req_id, **payload}))
            return await asyncio.wait_for(future, timeout=_RPC_TIMEOUT)
        except TimeoutError as error:
            raise NotRouted("The webhook relay didn't answer in time.") from error
        except (OSError, websockets.WebSocketException) as error:
            raise NotRouted("The webhook relay connection failed.") from error
        finally:
            self._pending.pop(req_id, None)

    async def _register(self, provider: str, route: str, connection_id: str) -> str:
        answer = await self._rpc(
            {
                "op": "register",
                "provider": provider,
                "route": route,
                "connection_id": connection_id,
            }
        )
        claims = self._claims.setdefault(connection_id, [])
        if (provider, route) not in claims:
            claims.append((provider, route))
        callback_url = str(answer.get("callback_url") or "")
        if not callback_url and self._public_url:
            callback_url = f"{self._public_url}/events/{provider}/{route}"
        if not callback_url:
            raise NotRouted("The webhook relay returned no callback URL.")
        return callback_url

    async def route(self, provider: str, route: str, connection_id: str) -> str:
        return await self._register(provider, route, connection_id)

    async def gmail(self, route: str, connection_id: str, token: str) -> GmailRoute:
        await asyncio.wait_for(self._ready.wait(), timeout=5.0)
        if not self._gmail_topic or not self._gmail_sa:
            raise NotRouted("The webhook relay doesn't provide Gmail Pub/Sub settings.")
        async with self._client() as http:
            mailbox = await webhook_identity.gmail_mailbox(http, token)
        door = self._gmail_door or route
        callback_url = await self._register("google", door, connection_id)
        return GmailRoute(mailbox, callback_url, self._gmail_topic, self._gmail_sa)

    async def slack(self, connection_id: str, token: str) -> SlackRoute:
        async with self._client() as http:
            workspace_id, user_id, channels = await webhook_identity.slack_identity(http, token)
        door = webhook_identity.stable_slack_route(self._slack_door)
        await self._register("slack", door, connection_id)
        return SlackRoute(door, workspace_id, user_id, channels)

    async def linear(self, route: str, connection_id: str, token: str) -> LinearRoute:
        async with self._client() as http:
            identity = await webhook_identity.linear_identity(http, token)
        await self._register("linear", route, connection_id)
        return identity

    async def github(self, route: str, connection_id: str, token: str) -> GitHubRoute:
        async with self._client() as http:
            identity = await webhook_identity.github_identity(http, token)
        await self._register("github", route, connection_id)
        return identity

    async def model_relay(self) -> str:
        try:
            await asyncio.wait_for(self._ready.wait(), timeout=5.0)
        except TimeoutError as error:
            raise NotRouted("The webhook relay isn't connected yet.") from error
        if not self._public_url:
            raise NotRouted("The webhook relay provided no public URL.")
        return model_relay_route.address(self._public_url, config.profile_name())

    async def forget(self, connection_id: str) -> None:
        self._claims.pop(connection_id, None)
        if self._ws is not None and self._ready.is_set():
            await self._rpc({"op": "forget", "connection_id": connection_id})
