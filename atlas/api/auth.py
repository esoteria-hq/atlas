"""The profile token check, with separately verified OAuth returns and Linear event deliveries."""

import asyncio
import contextlib
import hmac
import logging
import math
import re
import time
from collections.abc import Callable

from fastapi import FastAPI, Request, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from starlette.websockets import WebSocket

from atlas import client_description, config, paths, profile_tokens
from atlas.api.contracts.account import AccountSignOutResult
from atlas.api.contracts.compatibility import CLIENT_VERSION_SUBPROTOCOL
from atlas.api.sign_ins import CALLBACK_PATH
from atlas.bearer import (
    AUTH_COOKIE,
    BEARER_SUBPROTOCOL,
    authenticated_by_cookie,
    presented_token,
    refuse,
    token_digest,
)
from atlas.model_relay_route import profile_of as model_relay_profile
from atlas.profile_tokens import (
    DeviceToken,
    create_device_token,
    forget_token,
    list_device_tokens,
    revoke_device_token,
    save_token,
)
from atlas.sign_in_return import ADMIN_LINK_PREFIX, LOOPBACK_PATH, is_share
from atlas.source_event_route import route_of

__all__ = [
    "DeviceToken",
    "OpenSockets",
    "REFUSALS_LOGGED_A_MINUTE",
    "RequireProfileToken",
    "TOKEN_ENDED",
    "accept_with_bearer",
    "add_sign_out_route",
    "create_device_token",
    "forget_token",
    "is_profile_token",
    "list_device_tokens",
    "reached_without_the_desktop",
    "revoke_device_token",
    "save_token",
]

logger = logging.getLogger(__name__)

REFUSALS_LOGGED_A_MINUTE = 10
# A WebSocket's "policy violation": the token it opened with has ended.
TOKEN_ENDED = 1008
_PLAIN_PART = re.compile(r"[A-Za-z0-9_.-]{0,40}")


def _watch_device(digest: str, ended: asyncio.Event) -> Callable[[], None]:
    # A separate `atlas token revoke` process replaces tokens.json. Re-check the key
    # before admitting traffic after a change, and once a second on idle device sockets.
    stamp: tuple[int, int, int] | None = None

    def check_device() -> None:
        nonlocal stamp
        if ended.is_set():
            return
        try:
            info = paths.device_tokens().stat()
        except OSError:
            ended.set()
            return
        changed = info.st_ino, info.st_mtime_ns, info.st_size
        if changed != stamp:
            stamp = changed
            if profile_tokens.find_device_token_by_digest(digest) is None:
                ended.set()

    return check_device


class OpenSockets:
    """The WebSockets tokens let in, keyed by token digest so ending a device token closes only
    its sockets, and ending the primary token closes all sockets with `TOKEN_ENDED`."""

    def __init__(self) -> None:
        self._open: dict[asyncio.Event, str] = {}

    def close_all(self) -> None:
        for ended in list(self._open):
            ended.set()

    def close_for(self, digest: str) -> None:
        target = digest.lower()
        for ended, opened_with in list(self._open.items()):
            if hmac.compare_digest(opened_with, target):
                ended.set()

    async def carry(
        self, app: ASGIApp, scope: Scope, receive: Receive, send: Send, *, digest: str = ""
    ) -> None:
        ended = asyncio.Event()

        paired = digest != profile_tokens.primary_token_hash()
        check_device = _watch_device(digest, ended) if paired else None

        async def close_once_ended() -> None:
            if check_device is not None:
                while not ended.is_set():
                    with contextlib.suppress(TimeoutError):
                        async with asyncio.timeout(1):
                            await ended.wait()
                    check_device()
            else:
                await ended.wait()
            with contextlib.suppress(OSError, RuntimeError):
                await send({"type": "websocket.close", "code": TOKEN_ENDED})

        async def receiving() -> Message:
            message = await receive()
            if check_device is not None:
                check_device()
            if ended.is_set():
                await closer
                return {"type": "websocket.disconnect", "code": TOKEN_ENDED}
            return message

        async def sending(message: Message) -> None:
            if check_device is not None:
                check_device()
            if not ended.is_set():
                await send(message)

        closer = asyncio.create_task(close_once_ended())
        self._open[ended] = digest.lower()
        try:
            await app(scope, receiving, sending)
        finally:
            self._open.pop(ended, None)
            closer.cancel()


def add_sign_out_route(app: FastAPI, sockets: OpenSockets) -> None:
    """`POST /account/sign-out`: on a self-hosted engine, a browser cookie sign-out clears the
    cookie without touching stored tokens; a per-device token revokes only that device and closes
    only its sockets; the primary profile token ends `token.sha256` and closes all sockets."""

    @app.post("/account/sign-out")
    async def sign_out(request: Request, response: Response) -> AccountSignOutResult:
        if not config.self_hosted():
            return AccountSignOutResult(signed_out=0)
        if authenticated_by_cookie(request.scope):
            response.delete_cookie(key=AUTH_COOKIE, path="/", httponly=True, samesite="strict")
            return AccountSignOutResult(signed_out=1)
        presented = presented_token(request.scope)
        if presented:
            digest = token_digest(presented)
            if not hmac.compare_digest(profile_tokens.primary_token_hash(), digest):
                revoke_device_token(digest)
                sockets.close_for(digest)
                return AccountSignOutResult(signed_out=1)
        forget_token()
        sockets.close_all()
        return AccountSignOutResult(signed_out=1)


def is_profile_token(presented: str | None) -> bool:
    return _why_refused(presented) is None


def _why_refused(presented: str | None) -> str | None:
    if not presented:
        return "no token"
    hashes = profile_tokens.all_token_hashes()
    if not hashes:
        return "the profile has no token: signed out, or never set up"
    digest = token_digest(presented)
    if not any(hmac.compare_digest(digest, stored) for stored in hashes):
        return "a token that isn't the profile's"
    return None


class _Refusals:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._minute_from = -math.inf
        self._logged = 0
        self._counted = 0

    def refused(self, scope: Scope, why: str) -> None:
        now = self._clock()
        if now - self._minute_from >= 60:
            if self._counted:
                logger.warning(
                    "%d more requests were refused for their token, past the %d a minute logged",
                    self._counted,
                    REFUSALS_LOGGED_A_MINUTE,
                )
            self._minute_from, self._logged, self._counted = now, 0, 0
        if self._logged == REFUSALS_LOGGED_A_MINUTE:
            self._counted += 1
            return
        self._logged += 1
        client = scope.get("client")
        logger.warning(
            "Refused %s %s from %s: %s",
            scope.get("method", "WS"),
            _loggable_first_part(scope["path"]),
            client[0] if client else "an unknown address",
            why,
        )


def _loggable_first_part(path: str) -> str:
    first, _, rest = path.removeprefix("/").partition("/")
    if not _PLAIN_PART.fullmatch(first):
        return "an unusual path"
    return f"/{first}/…" if rest else f"/{first}"


class RequireProfileToken:
    """ASGI middleware: refuses with 401 any HTTP request or WebSocket without the token, except
    a sign-in's return (`GET /oauth/callback`, or `GET /` through Esoteria's desktop app) and an
    admin link (`GET /connect/<link>`): the
    browser carries no token, and the state it brings back, or the link, is checked instead
    (`atlas.api.sign_ins`, `atlas.api.admin_links`). Linear event POSTs are separately verified
    by `atlas.api.linear_events` before any receipt or execution."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        sockets: OpenSockets,
        # real clock: paces only how often the log names a refusal
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.app = app
        self._sockets = sockets
        self._refusals = _Refusals(clock)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or reached_without_the_desktop(scope):
            await self.app(scope, receive, send)
            return
        presented = presented_token(scope)
        why = _why_refused(presented)
        if why is None and scope["type"] == "websocket":
            digest = token_digest(presented) if presented else ""
            await self._sockets.carry(self.app, scope, receive, send, digest=digest)
            return
        if why is None:
            await self.app(scope, receive, send)
            return
        self._refusals.refused(scope, why)
        await refuse(scope, receive, send, 401, {"WWW-Authenticate": "Bearer"})


def reached_without_the_desktop(scope: Scope) -> bool:
    """A request no desktop makes, so it carries neither the token nor a desktop version: a
    sign-in's return, an admin link, a share, the public OAuth client description, a provider's
    event delivery, a coding job's model call (its job's token, `atlas.api.model_relay`), or the
    self-hosted web entry pages. Each checks itself."""
    return (
        _is_sign_in_return(scope)
        or _is_admin_link(scope)
        or _is_self_hosted_web_entry(scope)
        or _is_client_description(scope)
        or is_share(scope)
        or route_of(scope) is not None
        or model_relay_profile(scope) is not None
    )


def _is_self_hosted_web_entry(scope: Scope) -> bool:
    if scope["type"] != "http":
        return False
    path = scope["path"]
    method = scope["method"]
    if path == "/pairing/exchange" and method == "POST":
        return True
    return (path == "/sign-in" and method in ("GET", "POST")) or (
        path == "/app" and method == "GET"
    )


def _is_client_description(scope: Scope) -> bool:
    return (
        scope["type"] == "http"
        and scope["method"] == "GET"
        and scope["path"] == client_description.PATH
    )


def _is_sign_in_return(scope: Scope) -> bool:
    return (
        scope["type"] == "http"
        and scope["method"] == "GET"
        and scope["path"] in (CALLBACK_PATH, LOOPBACK_PATH)
    )


def _is_admin_link(scope: Scope) -> bool:
    return (
        scope["type"] == "http"
        and scope["method"] == "GET"
        and scope["path"].startswith(ADMIN_LINK_PREFIX)
    )


async def accept_with_bearer(socket: WebSocket) -> None:
    """Accept a WebSocket, echoing the `atlas-bearer.<token>` or `atlas-client.<version>`
    subprotocol the client offered.

    Per RFC 6455, browsers abort a WebSocket handshake if they send `Sec-WebSocket-Protocol`
    (such as `atlas-client.<version>` on cookie-authenticated web UI sockets) and the server
    omits it in the 101 reply."""
    offered: list[str] = socket.scope.get("subprotocols", [])
    chosen = next(
        (p for p in offered if p.startswith(BEARER_SUBPROTOCOL)),
        next((p for p in offered if p.startswith(CLIENT_VERSION_SUBPROTOCOL)), None),
    )
    await socket.accept(subprotocol=chosen)
