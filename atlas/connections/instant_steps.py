"""One app's setup or removal steps, each on its own: a step that fails leaves the others done, and
the first failure is raised once all have been tried (`instant_sources` keeps it on source
health)."""

from collections.abc import Awaitable, Callable

import httpx

from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.integrations.route_broker import NotRouted, RouteBroker

type Step = Callable[[Reach, RouteBroker], Awaitable[None]]
# What a step can fail with: the app, the route broker, the network, or what the app answered.
FAILURES = (ProviderError, NotRouted, httpx.HTTPError, ValueError)


async def each(reach: Reach, broker: RouteBroker, steps: list[Step]) -> None:
    failed: Exception | None = None
    for step in steps:
        try:
            await step(reach, broker)
        except FAILURES as error:
            failed = failed or error
    if failed:
        raise failed
