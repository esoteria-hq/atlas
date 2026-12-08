"""The user's bearer token on a request, shared by the gateway and the profile's own check, and the
Device and Account the gateway names beside it.

It rides `Authorization: Bearer` or, on a WebSocket, the `atlas-bearer.<token>` subprotocol (browser
sockets can't set headers); only its SHA-256 is ever stored. The gateway alone sets the headers it
names (docs/adr/2026-10-17-accounts-and-a-key-per-device.md,
docs/adr/2026-11-07-the-gateway-names-the-account-to-its-profile.md).
"""

import hashlib
import logging
from collections.abc import Mapping
from contextvars import ContextVar
from http.cookies import CookieError, SimpleCookie
from typing import Literal, get_args
from urllib.parse import quote, unquote, urlsplit

from starlette.responses import Response
from starlette.types import Receive, Scope, Send
from starlette.websockets import WebSocket

BEARER_SUBPROTOCOL = "atlas-bearer."
AUTH_COOKIE = "atlas_token"
DEVICE_HEADER = "x-atlas-device"
DEVICE_KIND_HEADER = "x-atlas-device-kind"
# The email the website's sign-in proved of whoever opens a share (`atlas.api.shares`): only the
# gateway sets it, dropping any copy a client sent, as it does the Device's.
VIEWER_HEADER = "x-atlas-viewer"
# The name of the Account the user signed in to Atlas with, as Google or Microsoft gave it,
# percent-encoded so any character keeps in a header (`account_name_header`, `named_account`).
ACCOUNT_NAME_HEADER = "x-atlas-account-name"
# Whose model key the Account's Plan runs on: Esoteria's (the full Plan, a Free plan) or the
# user's own (the Own-key plan).
PLAN_HEADER = "x-atlas-plan"

type RunsOn = Literal["atlas-key", "own-key"]
_RUNS_ON: tuple[RunsOn, ...] = get_args(RunsOn.__value__)


def _direct_token(scope: Scope) -> str | None:
    """Bearer header or WebSocket subprotocol token, ignoring cookies."""
    for name, value in scope.get("headers", []):
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
    for offered in scope.get("subprotocols", []):
        if offered.startswith(BEARER_SUBPROTOCOL) and len(offered) > len(BEARER_SUBPROTOCOL):
            return offered[len(BEARER_SUBPROTOCOL) :]
    return None


def cookie_token(scope: Scope) -> str | None:
    """The `atlas_token` cookie carried on a same-origin browser request; None when absent."""
    for name, value in scope.get("headers", []):
        if name == b"cookie":
            parsed: SimpleCookie = SimpleCookie()
            try:
                parsed.load(value.decode("latin-1"))
            except CookieError:
                continue
            morsel = parsed.get(AUTH_COOKIE)
            if morsel is not None and morsel.value.strip():
                return morsel.value.strip()
    return None


def _normalized_origin(scheme: str, netloc: str) -> tuple[str, str, int] | None:
    parts = urlsplit(f"{scheme.lower()}://{netloc.strip()}")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    effective_port = port if port is not None else (443 if parts.scheme == "https" else 80)
    return parts.scheme, parts.hostname.lower(), effective_port


def _scope_headers(scope: Scope) -> dict[bytes, str]:
    result: dict[bytes, str] = {}
    for name, value in scope.get("headers", []):
        if isinstance(name, bytes) and isinstance(value, bytes):
            result[name.lower()] = value.decode("latin-1")
    return result


def _scope_origin(scope: Scope) -> tuple[str, str, int] | None:
    headers = _scope_headers(scope)
    fwd_host = headers.get(b"x-forwarded-host", "").split(",")[-1].strip()
    host = fwd_host or headers.get(b"host", "").strip()
    if not host:
        return None
    fwd_proto = headers.get(b"x-forwarded-proto", "").split(",")[-1].strip().lower()
    raw_scheme = fwd_proto or ("https" if scope.get("scheme") in ("https", "wss") else "http")
    return _normalized_origin(raw_scheme, host)


def is_same_origin(scope: Scope) -> bool:
    """Whether a cookie-authenticated request matches this server's origin.

    WebSockets require an exact matching Origin header; mutating HTTP methods require a matching
    Origin or Referer header; safe HTTP methods reject any mismatched Origin header."""
    headers = _scope_headers(scope)
    expected = _scope_origin(scope)
    if expected is None:
        return False
    origin_header = headers.get(b"origin", "").strip()
    if origin_header:
        parts = urlsplit(origin_header)
        return _normalized_origin(parts.scheme, parts.netloc) == expected
    if scope["type"] == "websocket":
        return False
    method = str(scope.get("method", "GET")).upper()
    if method in ("GET", "HEAD", "OPTIONS"):
        return True
    referer = headers.get(b"referer", "").strip()
    if not referer:
        return False
    parts = urlsplit(referer)
    return _normalized_origin(parts.scheme, parts.netloc) == expected


def authenticated_by_cookie(scope: Scope) -> bool:
    """True when the request authenticates via the `atlas_token` cookie rather than Bearer."""
    return (
        _direct_token(scope) is None and cookie_token(scope) is not None and is_same_origin(scope)
    )


def presented_token(scope: Scope) -> str | None:
    """Authorization header, WebSocket subprotocol, or same-origin `atlas_token` cookie."""
    if direct := _direct_token(scope):
        return direct
    if (cookie := cookie_token(scope)) is not None and is_same_origin(scope):
        return cookie
    return None


def named_device(headers: Mapping[str, str], kind: str) -> str | None:
    """The id of the Device of `kind` ("website", "desktop") the gateway named; None for any
    other kind, the shared key, or no gateway (development). `headers`' names are lowercase."""
    if headers.get(DEVICE_KIND_HEADER) != kind:
        return None
    return headers.get(DEVICE_HEADER) or None


def account_name_header(name: str) -> tuple[bytes, bytes]:
    """The gateway's header naming the Account its user signed in to Atlas with."""
    return ACCOUNT_NAME_HEADER.encode(), quote(name, safe="").encode()


def named_account(headers: Mapping[str, str]) -> str | None:
    """The name of the Account the gateway named, its spaces collapsed; None when it named none
    (an Account without a name, or no gateway). `headers`' names are lowercase."""
    name = " ".join(unquote(headers.get(ACCOUNT_NAME_HEADER, "")).split())
    return name or None


def named_plan(headers: Mapping[str, str]) -> RunsOn | None:
    """Whose model key the gateway said the Account's Plan runs on; None when it said nothing
    (no Account, or no gateway) or anything else. `headers`' names are lowercase."""
    said = headers.get(PLAN_HEADER)
    return next((runs_on for runs_on in _RUNS_ON if runs_on == said), None)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# What uvicorn logs as an ERROR after any WebSocket answered with an HTTP refusal: it never counts
# the handshake as complete (uvicorn 0.54, websockets_sansio_impl.run_asgi).
UNFINISHED_HANDSHAKE = "ASGI callable returned without completing handshake."
_refused_socket: ContextVar[bool] = ContextVar("refused_socket", default=False)


class RefusedSocketsAreNoError(logging.Filter):
    """Drops uvicorn's unfinished-handshake ERROR for a socket `refuse` answered: a window signed
    out is refused as expected. A socket nothing refused that never opens still logs it."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not (_refused_socket.get() and record.getMessage() == UNFINISHED_HANDSHAKE)


async def refuse(
    scope: Scope, receive: Receive, send: Send, status: int, headers: dict[str, str]
) -> None:
    """Answer `status` with no body; a WebSocket is refused before accept, so nothing is read."""
    refusal = Response(status_code=status, headers=headers)
    if scope["type"] == "websocket":
        _refused_socket.set(True)
        await WebSocket(scope, receive, send).send_denial_response(refusal)
    else:
        await refusal(scope, receive, send)
