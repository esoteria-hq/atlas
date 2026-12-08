"""Linear telling Atlas of a change: the route broker routes this user's organization to a route
of the profile's own."""

import logging
import secrets

from atlas import config
from atlas.connections.reach import Reach
from atlas.integrations import linear_events
from atlas.integrations.route_broker import RouteBroker

logger = logging.getLogger(__name__)


async def install(reach: Reach, broker: RouteBroker) -> None:
    connection = reach.connection.id
    existing = [
        (route, bound)
        for route, bound in linear_events.routes_for_connection(connection)
        if bound.member_id
    ]
    if existing:
        for route, _bound in existing:
            await broker.route("linear", route, connection)
        return
    secret = config.secret("LINEAR_WEBHOOK_SECRET")
    if not secret:
        logger.error("Linear's instant notices need LINEAR_WEBHOOK_SECRET in the key file")
        raise ValueError(
            "Linear's instant updates aren't available yet on your Atlas. Esoteria is "
            "setting them up."
        )
    route = secrets.token_hex(16)
    member = await reach.call(lambda token: broker.linear(route, connection, token))
    linear_events.save(
        route,
        linear_events.Binding(
            connection,
            "",
            1,
            "",
            ("create", "update"),
            secret,
            ambient=True,
            member_id=member.user_id,
        ),
    )


async def remove(reach: Reach, broker: RouteBroker) -> None:
    """Nothing to stop at Linear: its app webhook serves every workspace; forgetting the routes is
    what stops this user's events."""
