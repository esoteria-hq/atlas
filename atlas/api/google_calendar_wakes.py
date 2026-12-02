"""Approaching selected meetings wake current preparation without requiring a calendar edit."""

from datetime import UTC, datetime
from typing import Any

from atlas.api import google_current
from atlas.connections.reach import Reach
from atlas.integrations import google_event_bindings as bindings
from atlas.store import briefs, observations
from atlas.store.db import transaction


def remember(
    reach: Reach, route: str, calendar: str, item: str, current: dict[str, Any], version: str
) -> None:
    event: dict[str, Any] = current.get("current_resource") or {}
    start: str | None = event.get("start", {}).get("dateTime")
    database = reach.using.database
    with transaction(database):
        if not start or event.get("status") == "cancelled":
            database.execute(
                "DELETE FROM google_calendar_wakes WHERE connection_id=? AND route=? "
                "AND calendar_id=? AND event_id=?",
                (reach.connection.id, route, calendar, item),
            )
            return
        moment = datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()
        if moment <= reach.now():
            return
        database.execute(
            "INSERT INTO google_calendar_wakes VALUES(?,?,?,?,?,?,0) "
            "ON CONFLICT(connection_id,route,calendar_id,event_id) DO UPDATE SET "
            "starts_at=excluded.starts_at,source_version=excluded.source_version,"
            "emitted=CASE WHEN starts_at=excluded.starts_at THEN emitted ELSE 0 END",
            (reach.connection.id, route, calendar, item, moment, version),
        )
        database.execute(
            "DELETE FROM google_calendar_wakes WHERE starts_at<?", (reach.now() - 86400,)
        )


def previous_start(
    reach: Reach, route: str, calendar: str, item: str, current: dict[str, Any]
) -> str | None:
    """When the event started as the last read kept it (`remember`), when this read moves it: a
    change notice shows only the new time, so without it a move reads as nothing new."""
    held = reach.using.database.execute(
        "SELECT starts_at FROM google_calendar_wakes WHERE connection_id=? AND route=? "
        "AND calendar_id=? AND event_id=?",
        (reach.connection.id, route, calendar, item),
    ).fetchone()
    event: dict[str, Any] = current.get("current_resource") or {}
    start: str | None = event.get("start", {}).get("dateTime")
    if held is None or (
        start and datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp() == held[0]
    ):
        return None
    return datetime.fromtimestamp(held[0], UTC).isoformat()


async def collect(reach: Reach, route: str, accepted: bindings.Binding, authorize: Any) -> None:
    database, now = reach.using.database, reach.now()
    due = database.execute(
        "SELECT calendar_id,event_id,starts_at FROM google_calendar_wakes "
        "WHERE connection_id=? AND route=? AND emitted=0 AND starts_at BETWEEN ? AND ? "
        "ORDER BY starts_at LIMIT 20",
        (reach.connection.id, route, now, now + 15 * 60),
    ).fetchall()
    for calendar, item, starts_at in due:
        if calendar not in accepted.resources:
            continue
        current = await google_current.snapshot(reach, "calendar", calendar, item)
        authorize()
        event: dict[str, Any] = current.get("current_resource") or {}
        start: str | None = event.get("start", {}).get("dateTime")
        if not start or event.get("status") == "cancelled":
            remember(reach, route, calendar, item, current, google_current.fingerprint(current))
            continue
        moment = datetime.fromisoformat(start.replace("Z", "+00:00")).timestamp()
        if not now <= moment <= now + 15 * 60:
            remember(reach, route, calendar, item, current, google_current.fingerprint(current))
            continue
        if briefs.prepared(database, reach.connection.id, item):
            _settle(reach, route, calendar, item, starts_at)
            continue
        context: dict[str, object] = {
            **current,
            "approaching_meeting": True,
            "meeting_held": False,
            "route": route,
            "binding_revision": accepted.revision,
            "selected_resource": calendar,
            "item": item,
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
                    "google.calendar",
                    reach.connection.id,
                    calendar + "/" + item,
                    "approaching:" + str(moment) + ":" + str(accepted.revision),
                    now,
                    context,
                ),
                now,
            )
            database.execute(
                "UPDATE google_calendar_wakes SET emitted=1,starts_at=? WHERE connection_id=? "
                "AND route=? AND calendar_id=? AND event_id=? AND starts_at=?",
                (moment, reach.connection.id, route, calendar, item, starts_at),
            )


def _settle(reach: Reach, route: str, calendar: str, item: str, starts_at: float) -> None:
    """The approaching meeting needs no run of its own: its brief prepares it."""
    with transaction(reach.using.database):
        reach.using.database.execute(
            "UPDATE google_calendar_wakes SET emitted=1 WHERE connection_id=? AND route=? "
            "AND calendar_id=? AND event_id=? AND starts_at=?",
            (reach.connection.id, route, calendar, item, starts_at),
        )
