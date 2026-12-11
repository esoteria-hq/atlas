"""Fixed provider routes relay bounded callbacks to the Profile that verifies their authority."""

from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from atlas import paths
from atlas.gateway import callback_body
from atlas.gateway.socket_relay import GatewayRelay


async def deliver(
    door: GatewayRelay,
    scope: Scope,
    receive: Receive,
    send: Send,
    target: tuple[str, str],
) -> tuple[str | None, int]:
    """Body and query never select a Profile; original proof headers survive byte for byte."""
    provider, route = target
    profile = door.registry.source_event(provider, route)
    if profile is None:
        await JSONResponse({"error": "Unknown event route."}, status_code=404)(scope, receive, send)
        return None, 404
    raw = await callback_body.read(scope, receive, send)
    if isinstance(raw, int):
        return None, raw

    async def replay():
        return {"type": "http.request", "body": raw, "more_body": False}

    return profile, await door.relay.relay(
        scope, replay, send, paths.profile_socket(profile, door.sockets)
    )
