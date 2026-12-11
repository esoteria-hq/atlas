"""`atlas routes`: the route broker as the server runs it (atlas-routes.service, root), on its
socket for the profiles."""

import logging

import httpx

from atlas import paths
from atlas.machines.socket import serve_broker
from atlas.routes import settings
from atlas.routes.broker import RouteBroker
from atlas.routes.identities import VendorIdentities

logger = logging.getLogger(__name__)

_REFUSED = "Only Atlas's profiles may use the route broker."


async def run() -> None:
    """Serve until stopped."""
    async with httpx.AsyncClient() as http:
        broker = RouteBroker(
            settings.load, VendorIdentities(http), paths.GATEWAY_REGISTRY, paths.REGISTRY_LOCK
        )
        server = await serve_broker(broker.answer, paths.ROUTE_BROKER_SOCKET, refused=_REFUSED)
        if settings.load().public_url is None:
            logger.warning("no %s: profiles can't be routed until it exists", paths.SERVER_URL)
        await server.serve_forever()
