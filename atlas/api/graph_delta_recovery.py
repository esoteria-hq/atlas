"""Selected Graph calendar windows advance; expired deltas recover bounded current references."""

import json
from datetime import UTC, datetime
from typing import Any

from atlas.connections.reach import Reach
from atlas.integrations.graph_event_bindings import Binding

# How far ahead a calendar's window reaches.
AHEAD = 30 * 86400


def start(bound: Binding, now: float) -> tuple[str, dict[str, object]]:
    if bound.product == "drive":
        return "/" + bound.resource + "/delta", {"token": "latest", "$top": 20, "$select": "id"}
    return "/me/calendarView/delta", {
        "startDateTime": datetime.fromtimestamp(now - 7 * 86400, UTC).isoformat(),
        "endDateTime": datetime.fromtimestamp(now + AHEAD, UTC).isoformat(),
        "$top": 20,
        "$select": "id",
    }


def link(bound: Binding, marker: str | None, now: float) -> str | None:
    if not marker or bound.product != "calendar":
        return marker
    if not marker.startswith("{"):
        return marker
    saved: dict[str, Any] = json.loads(marker)
    return str(saved["link"]) if float(saved["until"]) > now + 7 * 86400 else None


def marker(bound: Binding, found: dict[str, Any], previous: str | None, now: float) -> str | None:
    delta = found.get("@odata.deltaLink")
    if not delta:
        return previous
    if bound.product != "calendar":
        return str(delta)
    until = now + AHEAD
    if previous and previous.startswith("{") and link(bound, previous, now):
        until = float(json.loads(previous)["until"])
    return json.dumps({"link": delta, "until": until})


def known(reach: Reach, bound: Binding) -> list[str]:
    """No whole-drive mirror: retain at most twenty already observed exact references."""
    rows = reach.using.database.execute(
        "SELECT resource,MAX(received_at) FROM proactive_observations "
        "WHERE source=? AND connection_id=? GROUP BY resource "
        "ORDER BY MAX(received_at) DESC LIMIT 20",
        ("graph." + bound.product, reach.connection.id),
    )
    prefix = (
        "me/events/"
        if bound.product == "calendar"
        else bound.resource.removesuffix("/root") + "/items/"
    )
    return [row[0] for row in rows if row[0].startswith(prefix)]
