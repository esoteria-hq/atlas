"""The rep's time zone on every request to their cloud computer (`Atlas-Rep-Timezone`), which
everything it starts for a task keeps: Chrome, terminal commands and apps
(docs/adr/2026-10-12-the-reps-clock-follows-their-computer.md)."""

import httpx

from atlas import config

HEADER = "Atlas-Rep-Timezone"


async def name_the_reps_zone(request: httpx.Request) -> None:
    """An httpx request hook: the rep's time zone as their profile knows it now; none while it is
    unknown, so the cloud computer keeps the last it heard (UTC before any)."""
    zone = config.rep_timezone()
    if zone is not None:
        request.headers[HEADER] = zone.key
