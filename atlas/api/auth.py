"""The profile token check, with separately verified OAuth returns and Linear event deliveries.

Only the token's SHA-256 is stored, and it is read on every request so a rotated token works at
once. With no stored hash every token-authenticated request is refused. A WebSocket the check
lets through opens with
`accept_with_bearer`, so a client that sent its token as a subprotocol gets it echoed.
"""

import hmac
import os

from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocket

from atlas import paths
from atlas.api.sign_ins import CALLBACK_PATH
from atlas.bearer import BEARER_SUBPROTOCOL, presented_token, refuse, token_digest
from atlas.model_relay_route import profile_of as model_relay_profile
from atlas.sign_in_return import ADMIN_LINK_PREFIX, LOOPBACK_PATH, is_share
from atlas.source_event_route import route_of


def save_token(token: str) -> None:
    """Make `token` the profile's token, replacing any other. Only its hash is written."""
    path = paths.token_hash()
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(token_digest(token) + "\n")
    os.replace(staged, path)


def is_profile_token(presented: str | None) -> bool:
    if not presented:
        return False
    try:
        stored = paths.token_hash().read_text().strip()
    except FileNotFoundError:
        return False
    return bool(stored) and hmac.compare_digest(token_digest(presented), stored)


class RequireProfileToken:
    """ASGI middleware: refuses with 401 any HTTP request or WebSocket without the token, except
    a sign-in's return (`GET /oauth/callback`, or `GET /` through Esoteria's desktop app) and an
    admin link (`GET /connect/<link>`): the
    browser carries no token, and the state it brings back, or the link, is checked instead
    (`atlas.api.sign_ins`, `atlas.api.admin_links`). Linear event POSTs are separately verified
    by `atlas.api.linear_events` before any receipt or execution."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] not in ("http", "websocket")
            or reached_without_the_desktop(scope)
            or is_profile_token(presented_token(scope))
        ):
            await self.app(scope, receive, send)
            return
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
    """`GET /oauth/callback`, or `GET /`, where a sign-in through Esoteria's desktop app returns."""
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

    `RequireProfileToken` has already refused a socket without the profile's token; this only
    completes the handshake. A browser-style client (the desktop) can't set an Authorization
    header, so its token rides as a subprotocol, and it drops a connection whose server echoes
    none (old Atlas ADR-097).
    """
    offered: list[str] = socket.scope.get("subprotocols", [])
    await socket.accept(
        subprotocol=next((p for p in offered if p.startswith(BEARER_SUBPROTOCOL)), None)
    )
