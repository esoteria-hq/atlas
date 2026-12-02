"""The cloud computer's challenge counts as the engine reads them (`GET /challenges`): one count
per day, site, kind and route, with what came of those challenges, read without waking the cloud
computer."""

from dataclasses import dataclass
from typing import Any, cast

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_answers import answered, response_object
from atlas.integrations.cloud_computer_types import BrowsingRoute

_ROUTES: dict[str, BrowsingRoute] = {"cloud": "cloud", "mac": "mac"}


@dataclass(frozen=True)
class ChallengeCount:
    """How often pages on `site` showed a challenge of `kind` on `day` (UTC, ISO) over `route`,
    and of those how many Atlas attempted, passed, and handed to the user with Take over."""

    day: str
    site: str
    kind: str
    route: BrowsingRoute
    count: int
    attempted: int = 0
    passed: int = 0
    handed_over: int = 0


async def challenge_counts(computer: CloudComputer) -> list[ChallengeCount]:
    """Every count the cloud computer keeps on a route the engine knows, in no order.
    CloudComputerError, in plain words, while it is asleep or doesn't answer; it is never woken
    for this."""
    response = await computer.wake_recovery.read_awake("/challenges")
    answer = answered(response, response_object(response))
    routes: dict[str, Any] = answer.get("routes") or {}
    if not routes and answer.get("days"):
        # A cloud computer from before routes met every challenge on the Cloud route.
        routes = {"cloud": answer["days"]}
    # Before outcomes were counted, a cloud computer answered none.
    outcomes = _rows(answer.get("outcomes") or {})
    met = _rows(routes)
    return [
        ChallengeCount(
            *key,
            count=int(met.get(key, 0)),
            attempted=int(outcomes.get(key, {}).get("attempted", 0)),
            passed=int(outcomes.get(key, {}).get("passed", 0)),
            handed_over=int(outcomes.get(key, {}).get("handed_over", 0)),
        )
        for key in dict.fromkeys([*met, *outcomes])
    ]


type _Key = tuple[str, str, str, BrowsingRoute]


def _rows(routes: dict[str, Any]) -> dict[_Key, Any]:
    """Route, then day, site and kind, flattened to one value per (day, site, kind, route)."""
    return {
        (day, site, kind, route): value
        for name, days in routes.items()
        if (route := _ROUTES.get(name)) is not None
        for day, sites in cast(dict[str, Any], days).items()
        for site, kinds in cast(dict[str, Any], sites).items()
        for kind, value in cast(dict[str, Any], kinds).items()
    }
