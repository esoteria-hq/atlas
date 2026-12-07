"""The profile token check, with separately verified OAuth returns and Linear event deliveries."""

import hmac
import logging
import math
import os
import re
import time
from collections.abc import Callable

from fastapi import FastAPI, HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocket

from atlas import config, paths
from atlas.api.contracts.account import AccountSignOutResult
from atlas.api.sign_ins import CALLBACK_PATH
from atlas.bearer import (
    BEARER_SUBPROTOCOL,
    presented_token,
    refuse,
    token_digest,
)
from atlas.model_relay_route import profile_of as model_relay_profile
from atlas.sign_in_return import ADMIN_LINK_PREFIX, LOOPBACK_PATH, is_share
from atlas.source_event_route import route_of

logger = logging.getLogger(__name__)

# The most refusals the log names one by one in a minute; past it they are only counted.
REFUSALS_LOGGED_A_MINUTE = 10
_PLAIN_PART = re.compile(r"[A-Za-z0-9_.-]{0,40}")


def save_token(token: str) -> None:
    """Make `token` the profile's token, replacing any other. Only its hash is written."""
    path = paths.token_hash()
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(token_digest(token) + "\n")
    os.replace(staged, path)


def forget_token() -> None:
    """No token works until `save_token` sets a new one, as `atlas setup` does."""
    paths.token_hash().unlink(missing_ok=True)


def add_sign_out_route(app: FastAPI) -> None:
    """`POST /account/sign-out`, the desktop's Sign out on a self-hosted engine: it ends the
    profile's token, which every computer `atlas connect` set up shares, so each of them, and any
    copy of it, stops working. A profile the gateway serves refuses it, however it came, since
    the profile's token is the gateway's to present; the gateway answers this path for its own
    Devices."""

    @app.post("/account/sign-out")
    async def sign_out() -> AccountSignOutResult:
        if not config.self_hosted():
            raise HTTPException(404)
        forget_token()
        return AccountSignOutResult(signed_out=1)


def is_profile_token(presented: str | None) -> bool:
    return _why_refused(presented) is None


def _why_refused(presented: str | None) -> str | None:
    """Why `presented` isn't the profile's token, in words for the log; None when it is."""
    if not presented:
        return "no token"
    try:
        stored = paths.token_hash().read_text().strip()
    except FileNotFoundError:
        stored = ""
    if not stored:
        return "the profile has no token: signed out, or never set up"
    if not hmac.compare_digest(token_digest(presented), stored):
        return "a token that isn't the profile's"
    return None


class _Refusals:
    """Each refused request on a line of the log: its method, the route its path would reach
    (`_first_part`) and its address, and why, never what it presented. At most
    `REFUSALS_LOGGED_A_MINUTE` a minute, so a flood can't fill the log; the rest are counted, and
    the count is said before the next line."""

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
            _first_part(scope["path"]),
            client[0] if client else "an unknown address",
            why,
        )


def _first_part(path: str) -> str:
    """Only the first part of `path` (`/connect/…`): an admin link, a share or an event route
    carries its secret in a later part, and a path's text is the sender's, so beyond a plain
    first part it could forge a line of the log."""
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

    # real clock: paces only how often the log names a refusal
    def __init__(self, app: ASGIApp, clock: Callable[[], float] = time.monotonic) -> None:
        self.app = app
        self._refusals = _Refusals(clock)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket") or reached_without_the_desktop(scope):
            await self.app(scope, receive, send)
            return
        why = _why_refused(presented_token(scope))
        if why is None:
            await self.app(scope, receive, send)
            return
        self._refusals.refused(scope, why)
        await refuse(scope, receive, send, 401, {"WWW-Authenticate": "Bearer"})


def reached_without_the_desktop(scope: Scope) -> bool:
    """A request no desktop makes, so it carries neither the token nor a desktop version: a
    sign-in's return, an admin link, a share, a provider's event delivery, a coding job's model
    call (its job's token, `atlas.api.model_relay`). Each checks itself."""
    return (
        _is_sign_in_return(scope)
        or _is_admin_link(scope)
        or is_share(scope)
        or route_of(scope) is not None
        or model_relay_profile(scope) is not None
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
    """Accept a WebSocket, echoing the `atlas-bearer.<token>` subprotocol the client offered.

    A browser-style client can't set an Authorization header, so its token rides as a subprotocol,
    and it drops a connection whose server echoes none."""
    offered: list[str] = socket.scope.get("subprotocols", [])
    await socket.accept(
        subprotocol=next((p for p in offered if p.startswith(BEARER_SUBPROTOCOL)), None)
    )
