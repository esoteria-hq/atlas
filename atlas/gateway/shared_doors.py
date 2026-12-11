"""The shared Gmail, Linear and GitHub doors: one address a vendor posts every user's notices to,
sent on to the profiles whose account the notice names (a GitHub App's event, its installation),
as the route broker verified it, at each one's own route
(docs/adr/2026-10-17-the-route-broker-routes-notices-by-verified-accounts.md). The gateway
checks no signature here: each profile verifies what reaches it, and a notice naming an account
nobody routes reaches nobody."""

import asyncio
import base64
import binascii
import json
from dataclasses import dataclass
from typing import Any, cast

from starlette.responses import JSONResponse
from starlette.types import Message, Receive, Scope, Send

from atlas import paths
from atlas.gateway import callback_body
from atlas.gateway.registry import SharedTarget
from atlas.gateway.socket_relay import GatewayRelay


@dataclass(frozen=True)
class _Fanout:
    raw: bytes
    provider: str
    targets: list[SharedTarget]


async def gmail(
    door: GatewayRelay, scope: Scope, receive: Receive, send: Send
) -> tuple[str | None, int]:
    """A Pub/Sub push names its mailbox inside its message; the owner's answer is the answer."""
    raw = await callback_body.read(scope, receive, send)
    if isinstance(raw, int):
        return None, raw
    mailbox = _mailbox(raw)
    if mailbox is None:
        return None, await _answer(scope, receive, send, 400, {"error": "Not a Gmail notice."})
    target = door.registry.gmail_account(mailbox)
    if target is None:
        # Pub/Sub retries anything but a success: a mailbox nobody routes is let go.
        return None, await _answer(scope, receive, send, 202, {"accepted": False})

    async def body() -> Message:
        return {"type": "http.request", "body": raw, "more_body": False}

    socket = paths.profile_socket(target.profile, door.sockets)
    return target.profile, await door.relay.relay(
        _at(scope, "google", target.route), body, send, socket
    )


async def linear(door: GatewayRelay, scope: Scope, receive: Receive, send: Send) -> int:
    """An organization's event goes to each of its routed profiles; Linear retries the whole
    delivery, so only a profile that may take it later (5xx, unreachable) asks for a retry."""
    raw = await callback_body.read(scope, receive, send)
    if isinstance(raw, int):
        return raw
    try:
        document: object = json.loads(raw)
    except ValueError:
        return await _answer(scope, receive, send, 400, {"error": "Not a Linear event."})
    organization = (
        cast(dict[str, Any], document).get("organizationId") if isinstance(document, dict) else None
    )
    targets = door.registry.linear_accounts(organization) if isinstance(organization, str) else []
    if not targets:
        return await _answer(scope, receive, send, 200, {"accepted": False})
    return await _to_each(door, scope, receive, send, _Fanout(raw, "linear", targets))


async def github(door: GatewayRelay, scope: Scope, receive: Receive, send: Send) -> int:
    """A GitHub App event goes to each profile its installation was routed to. GitHub sends a
    delivery once (a person may send it again), so a profile that couldn't take it shows as a
    failed delivery there."""
    raw = await callback_body.read(scope, receive, send)
    if isinstance(raw, int):
        return raw
    try:
        document: object = json.loads(raw)
    except ValueError:
        return await _answer(scope, receive, send, 400, {"error": "Not a GitHub event."})
    installation = (
        cast(dict[str, Any], document).get("installation") if isinstance(document, dict) else None
    )
    identifier = (
        cast(dict[str, Any], installation).get("id") if isinstance(installation, dict) else None
    )
    targets = (
        door.registry.github_accounts(str(identifier))
        if isinstance(identifier, int) and not isinstance(identifier, bool)
        else []
    )
    if not targets:
        return await _answer(scope, receive, send, 200, {"accepted": False})
    return await _to_each(door, scope, receive, send, _Fanout(raw, "github", targets))


async def _to_each(
    door: GatewayRelay, scope: Scope, receive: Receive, send: Send, fanout: _Fanout
) -> int:
    outcomes = await asyncio.gather(
        *(_forward(door, scope, fanout.raw, fanout.provider, t) for t in fanout.targets)
    )
    status = 503 if any(outcome >= 500 for outcome in outcomes) else 200
    return await _answer(scope, receive, send, status, {"accepted": status == 200})


async def _forward(
    door: GatewayRelay,
    original: Scope,
    raw: bytes,
    provider: str,
    target: SharedTarget,
) -> int:
    """The event at the target's own route, naming the connection the route broker verified."""
    scope = _at(original, provider, target.route)
    header = f"x-atlas-{provider}-connection".encode()
    scope["headers"] = [
        (name, value) for name, value in scope.get("headers", []) if name.lower() != header
    ] + [(header, target.connection_id.encode())]

    async def body() -> Message:
        return {"type": "http.request", "body": raw, "more_body": False}

    async def discard(_message: Message) -> None:
        pass

    try:
        async with asyncio.timeout(2.5):
            return await door.relay.relay(
                scope, body, discard, paths.profile_socket(target.profile, door.sockets)
            )
    except TimeoutError:
        return 503


def _at(original: Scope, provider: str, route: str) -> dict[str, Any]:
    """The request as it reaches the profile: at the profile's own route for this account."""
    scope = dict(original)
    scope["path"] = f"/events/{provider}/{route}"
    scope["raw_path"] = scope["path"].encode()
    return scope


def _mailbox(raw: bytes) -> str | None:
    try:
        envelope: object = json.loads(raw)
        message = (
            cast(dict[str, Any], envelope).get("message") if isinstance(envelope, dict) else None
        )
        data = cast(dict[str, Any], message).get("data") if isinstance(message, dict) else None
        notice: object = json.loads(base64.b64decode(str(data), validate=True)) if data else None
    except (ValueError, binascii.Error):
        return None
    mailbox = cast(dict[str, Any], notice).get("emailAddress") if isinstance(notice, dict) else None
    return mailbox.lower() if isinstance(mailbox, str) and "@" in mailbox else None


async def _answer(
    scope: Scope, receive: Receive, send: Send, status: int, payload: dict[str, object]
) -> int:
    await JSONResponse(payload, status_code=status)(scope, receive, send)
    return status
