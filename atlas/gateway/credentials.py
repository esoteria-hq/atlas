"""What a relayed request carries to the profile in place of the credential the client sent.

The gateway presents the profile's own token on a Device's behalf and names the Device, the name
of the Account its user signed in with and whose model key the Account's Plan runs on, in headers
only it sets; any copy of those a client sent is dropped, so a profile can trust them
(docs/adr/2026-10-17-accounts-and-a-key-per-device.md,
docs/adr/2026-11-07-the-gateway-names-the-account-to-its-profile.md).
"""

from typing import cast

from starlette.types import Scope

from atlas.bearer import (
    ACCOUNT_NAME_HEADER,
    BEARER_SUBPROTOCOL,
    DEVICE_HEADER,
    DEVICE_KIND_HEADER,
    PLAN_HEADER,
    VIEWER_HEADER,
    account_name_header,
)
from atlas.gateway.accounts import Account, Device
from atlas.gateway.plans import Plan

_NAMING = {
    DEVICE_HEADER.encode(),
    DEVICE_KIND_HEADER.encode(),
    VIEWER_HEADER.encode(),
    ACCOUNT_NAME_HEADER.encode(),
    PLAN_HEADER.encode(),
}
_GATEWAYS_OWN = {b"authorization", *_NAMING}


def on_behalf(
    scope: Scope,
    profile_token: str,
    device: Device | None,
    account: Account | None,
    plan: Plan | None,
) -> tuple[Scope, str | None]:
    """`scope` carrying `profile_token` as its bearer and naming `device` (None for the shared
    key), the name `account` signed in with (none for an Account without one, or no Account:
    the profile keeps the last it was told) and whose model key `plan` runs on (none without a
    Plan), with the subprotocol the gateway echoes to the client
    itself: the bearer one it offered, else the first it offered (a browser drops a socket whose
    server echoes none of its offers, and the website's socket carries its key in the cookie, so
    the profile echoes nothing)."""
    headers = [
        (name, value)
        for name, value in cast(list[tuple[bytes, bytes]], scope.get("headers", []))
        if name not in _GATEWAYS_OWN
    ]
    headers.append((b"authorization", f"Bearer {profile_token}".encode()))
    if device is not None:
        headers.append((DEVICE_HEADER.encode(), device.id.encode()))
        headers.append((DEVICE_KIND_HEADER.encode(), (device.platform or device.kind).encode()))
    if account is not None and account.name:
        headers.append(account_name_header(account.name))
    if plan is not None:
        headers.append((PLAN_HEADER.encode(), plan.runs_on.encode()))
    offered = cast(list[str], scope.get("subprotocols", []))
    echoed = next((p for p in offered if p.startswith(BEARER_SUBPROTOCOL)), None) or next(
        iter(offered), None
    )
    relayed = dict(scope)
    relayed["headers"] = headers
    relayed["subprotocols"] = [p for p in offered if not p.startswith(BEARER_SUBPROTOCOL)]
    return relayed, echoed


def unnamed(scope: Scope) -> Scope:
    """`scope` as the client sent it, less any header naming a Device: every request the gateway
    takes starts so, whichever way it goes on."""
    relayed = dict(scope)
    relayed["headers"] = [
        (name, value)
        for name, value in cast(list[tuple[bytes, bytes]], scope.get("headers", []))
        if name not in _NAMING
    ]
    return relayed
