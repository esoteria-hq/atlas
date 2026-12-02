"""An Outlook meeting wakes Atlas shortly before it starts, as a Google one does
(`google_calendar_wakes`): each event Graph told Atlas of, and each meeting already ahead when the
calendar was first read, keeps its start, and as it comes near the event is read again and, still
on, handed to Atlas as an approaching meeting. A moved meeting waits for its new time; a cancelled
one never wakes."""

from datetime import UTC, datetime
from typing import Any, cast

from atlas.api import graph_current
from atlas.connections.reach import Reach
from atlas.integrations import graph_pages
from atlas.integrations.graph_event_bindings import Binding
from atlas.store import briefs, observations
from atlas.store.db import transaction

# How long before a meeting Atlas wakes to prepare.
LEAD_SECONDS = 15 * 60


def remember(reach: Reach, route: str, resource: str, event: dict[str, Any], version: str) -> None:
    database = reach.using.database
    moment = _start(event)
    with transaction(database):
        if moment is None or event.get("isCancelled"):
            database.execute(
                "DELETE FROM graph_calendar_wakes WHERE connection_id=? AND route=? AND resource=?",
                (reach.connection.id, route, resource),
            )
            return
        if moment <= reach.now():
            return
        database.execute(
            "INSERT INTO graph_calendar_wakes VALUES(?,?,?,?,?,0) "
            "ON CONFLICT(connection_id,route,resource) DO UPDATE SET "
            "starts_at=excluded.starts_at,source_version=excluded.source_version,"
            "emitted=CASE WHEN starts_at=excluded.starts_at THEN emitted ELSE 0 END",
            (reach.connection.id, route, resource, moment, version),
        )
        database.execute(
            "DELETE FROM graph_calendar_wakes WHERE starts_at<?", (reach.now() - 86400,)
        )


async def learn(reach: Reach, route: str, window: float) -> None:
    """The meetings already ahead within `window` seconds, as the calendar is first read: their
    starts are kept, so each wakes Atlas though nobody edits it."""
    now = reach.now()
    where = "/me/calendarView"
    params: dict[str, Any] | None = {
        "startDateTime": datetime.fromtimestamp(now, UTC).isoformat(),
        "endDateTime": datetime.fromtimestamp(now + window, UTC).isoformat(),
        "$select": "id,start,isCancelled",
        "$top": 100,
    }
    while True:
        page = await reach.call(
            lambda token, where=where, params=params: graph_pages.get(
                reach.http, token, where, params, prefer='outlook.timezone="UTC"'
            )
        )
        for found in page.get("value", []):
            event = cast(dict[str, Any], found) if isinstance(found, dict) else {}
            if identifier := event.get("id"):
                remember(reach, route, "me/events/" + str(identifier), event, "first-read")
        following = page.get("@odata.nextLink")
        if not following:
            break
        where, params = str(following), None


async def collect(reach: Reach, route: str, bound: Binding, authorize: Any) -> None:
    database, now = reach.using.database, reach.now()
    due = database.execute(
        "SELECT resource,starts_at FROM graph_calendar_wakes WHERE connection_id=? AND route=? "
        "AND emitted=0 AND starts_at BETWEEN ? AND ? ORDER BY starts_at LIMIT 20",
        (reach.connection.id, route, now, now + LEAD_SECONDS),
    ).fetchall()
    for resource, starts_at in due:
        current = await graph_current.snapshot(reach, bound, resource)
        authorize()
        event: dict[str, Any] = current.get("current_event") or {}
        moment = _start(event)
        version = graph_current.fingerprint(current)
        if moment is None or event.get("isCancelled") or not now <= moment <= now + LEAD_SECONDS:
            remember(reach, route, resource, event, version)
            continue
        if briefs.prepared(database, reach.connection.id, resource.rsplit("/", 1)[-1]):
            # Its brief prepares the meeting: no run of its own.
            with transaction(database):
                database.execute(
                    "UPDATE graph_calendar_wakes SET emitted=1 WHERE connection_id=? AND route=? "
                    "AND resource=? AND starts_at=?",
                    (reach.connection.id, route, resource, starts_at),
                )
            continue
        context: dict[str, object] = {
            **current,
            "approaching_meeting": True,
            "meeting_held": False,
            "route": route,
            "binding_revision": bound.revision,
            "account_grants": observations.grants_of(reach.connection),
            "meaning": (
                "Approaching meeting preparation; coordinate existing pre-meeting work "
                "and Open items. A calendar event never proves the meeting was held."
            ),
        }
        with transaction(database):
            observations.receive(
                database,
                observations.Observation(
                    "graph.calendar",
                    reach.connection.id,
                    resource,
                    "approaching:" + str(moment) + ":" + str(bound.revision),
                    now,
                    context,
                ),
                now,
            )
            database.execute(
                "UPDATE graph_calendar_wakes SET emitted=1,starts_at=? WHERE connection_id=? "
                "AND route=? AND resource=? AND starts_at=?",
                (moment, reach.connection.id, route, resource, starts_at),
            )


def _start(event: dict[str, Any]) -> float | None:
    """The start in UTC; Atlas asks Graph for times in UTC (`graph_current`)."""
    raw = event.get("start")
    start = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
    if start.get("timeZone") not in ("UTC", None):
        return None
    text = start.get("dateTime")
    if not isinstance(text, str):
        return None
    try:
        moment = datetime.fromisoformat(text.rstrip("Z")[:26])
    except ValueError:
        return None
    return moment.replace(tzinfo=UTC).timestamp()
