"""GitHub telling Atlas of a change: the GitHub App's one webhook serves every account that
installed it, and the route broker routes the App's installations this user's sign-in reaches to a
route of the profile's own, confirmed with their own sign-in. Asked again at every start, so an
installation added since is routed too; the route stays the same. The profile keeps only the
Repositories the user picked (`api.github_events`)."""

import logging
import secrets

from atlas import config
from atlas.connections.reach import Reach
from atlas.integrations.github import WEBHOOK_SECRET
from atlas.integrations.route_broker import RouteBroker
from atlas.store import github_events

logger = logging.getLogger(__name__)


async def install(reach: Reach, broker: RouteBroker) -> None:
    if not config.secret(WEBHOOK_SECRET):
        logger.error("GitHub's instant notices need %s in the key file", WEBHOOK_SECRET)
        raise ValueError(
            "GitHub's instant updates aren't available yet on your Atlas. Esoteria is "
            "setting them up."
        )
    database, connection = reach.using.database, reach.connection.id
    held = github_events.route_of(database, connection)
    route = held.route if held else secrets.token_hex(16)
    routed = await reach.call(lambda token: broker.github(route, connection, token))
    github_events.routed(
        database,
        connection,
        route,
        routed.installation_ids,
        routed.user_id,
        now=reach.using.clock().timestamp(),
    )


async def remove(reach: Reach, broker: RouteBroker) -> None:
    """Nothing to stop at GitHub: its App's webhook serves every installation; forgetting the
    route is what stops this user's events."""
    github_events.unrouted(reach.using.database, reach.connection.id)
