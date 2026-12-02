"""Calendar incremental tokens retain a bounded initial window across page and cursor recovery."""

import json
from typing import Any

from atlas.connections.reach import Reach
from atlas.integrations import google_observation as google
from atlas.store.source_positions import Position


async def read(
    reach: Reach, resource: str, position: Position | None
) -> tuple[dict[str, Any], str | None, tuple[float, float, str] | None]:
    now = reach.now()
    held: dict[str, Any] = json.loads(position.marker) if position and position.marker else {}
    marker = held.get("token") if held.get("until", 0) > now + 14 * 86400 else None
    window = (
        (position.catchup_after, position.catchup_before)
        if position and position.catchup_after is not None and position.catchup_before is not None
        else (now - 7 * 86400, now + 90 * 86400)
    )
    cursor = position.cursor if position else None
    page = await reach.call(
        lambda token: google.calendar_page(
            reach.http, token, resource, marker, cursor, window if marker is None else None
        )
    )
    if page.get("expired"):
        marker, cursor = None, None
        window = (now - 7 * 86400, now + 90 * 86400)
        page = await reach.call(
            lambda token: google.calendar_page(reach.http, token, resource, None, None, window)
        )
    next_token = page.get("nextSyncToken") or marker
    next_marker = (
        json.dumps({"token": next_token, "until": held["until"] if marker else window[1]})
        if next_token
        else None
    )
    catchup = (
        (window[0], window[1], "calendar-window")
        if page.get("nextPageToken") and marker is None
        else None
    )
    return page, next_marker, catchup
