"""The rep's bearer token on a request, shared by the gateway and the profile's own check, and
the Device and Account the gateway names beside it.

It rides `Authorization: Bearer` or, on a WebSocket, the `atlas-bearer.<token>` subprotocol
(browser sockets can't set headers; old Atlas ADR-097). Only its SHA-256 is ever stored. The
gateway names the Device a request came from in `DEVICE_HEADER` and `DEVICE_KIND_HEADER`, and the
name of the Account it signed in to in `ACCOUNT_NAME_HEADER` and whose model key its Plan runs on
in `PLAN_HEADER`, which it alone sets: it drops any copy a client sent
(docs/adr/2026-10-17-accounts-and-a-key-per-device.md,
docs/adr/2026-11-07-the-gateway-names-the-account-to-its-profile.md).
"""

import hashlib
import logging
from collections.abc import Mapping
from contextvars import ContextVar
from typing import Literal, get_args
from urllib.parse import quote, unquote

from starlette.responses import Response
from starlette.types import Receive, Scope, Send
from starlette.websockets import WebSocket

BEARER_SUBPROTOCOL = "atlas-bearer."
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


def presented_token(scope: Scope) -> str | None:
    """The Authorization header first, then a WebSocket subprotocol; None when neither has one."""
    for name, value in scope.get("headers", []):
        if name == b"authorization":
            scheme, _, token = value.decode("latin-1").partition(" ")
            if scheme.lower() == "bearer" and token.strip():
                return token.strip()
    for offered in scope.get("subprotocols", []):
        if offered.startswith(BEARER_SUBPROTOCOL) and len(offered) > len(BEARER_SUBPROTOCOL):
            return offered[len(BEARER_SUBPROTOCOL) :]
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
# Set in the connection's own task when `refuse` answers its WebSocket, where uvicorn logs that.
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
