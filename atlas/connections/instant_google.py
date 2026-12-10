"""Gmail, Google Calendar and Drive telling Atlas of a change: a mailbox watched into the server's
shared Pub/Sub door, the user's own calendars and the files Atlas made in their Drive (all Drive
shows it) on push channels to routes of the profile's own. What the bindings say, the observers
keep up (renewals, channels)."""

import secrets
from dataclasses import replace
from functools import partial
from typing import Any, cast

from atlas.connections.instant_steps import Step, each
from atlas.connections.reach import Reach
from atlas.integrations import google_channel_bindings as channels
from atlas.integrations import google_event_bindings as bindings
from atlas.integrations import google_observation as google
from atlas.integrations.route_broker import RouteBroker
from atlas.source_event_route import ROUTE

_MOST_CALENDARS = 64


async def install(reach: Reach, broker: RouteBroker) -> None:
    """Each product on its own: one that can't be set up leaves the others set up, and the first
    failure is raised once they've all been tried."""
    await each(reach, broker, [install_gmail, install_calendar, install_drive])


async def install_gmail(reach: Reach, broker: RouteBroker) -> None:
    if not reach.allows("Gmail"):
        return
    present = {bound.product for _route, bound in bindings.for_connection(reach.connection.id)}
    await (_gmail_now if "gmail" in present else _gmail)(reach, broker)


async def install_calendar(reach: Reach, broker: RouteBroker) -> None:
    if not reach.allows("Calendar"):
        return
    present = {bound.product for _route, bound in bindings.for_connection(reach.connection.id)}
    await (_calendars_now if "calendar" in present else _calendar)(reach, broker)


async def install_drive(reach: Reach, broker: RouteBroker) -> None:
    if not reach.allows("Drive"):
        return
    present = {bound.product for _route, bound in bindings.for_connection(reach.connection.id)}
    await (_drive_now if "drive" in present else _drive)(reach, broker)


def _callback_route(callback_url: str, fallback: str) -> str:
    tail = callback_url.rstrip("/").rsplit("/", 1)[-1]
    return tail if ROUTE.fullmatch(tail) else fallback


async def _gmail(reach: Reach, broker: RouteBroker) -> None:
    connection, route = reach.connection.id, secrets.token_hex(16)
    door = await reach.call(lambda token: broker.gmail(route, connection, token))
    stored_route = _callback_route(door.callback_url, route)
    bindings.save(
        stored_route,
        bindings.Binding(
            connection,
            "gmail",
            (door.mailbox,),
            1,
            door.callback_url,
            door.topic,
            door.service_account,
        ),
    )


async def _gmail_now(reach: Reach, broker: RouteBroker) -> None:
    for route, bound in bindings.for_connection(reach.connection.id):
        if bound.product != "gmail":
            continue
        door = await reach.call(
            lambda token, route=route: broker.gmail(route, reach.connection.id, token)
        )
        current = replace(
            bound,
            resources=(door.mailbox,),
            callback_url=door.callback_url,
            topic=door.topic,
            service_account=door.service_account,
        )
        if current != bound:
            bindings.save(route, replace(current, revision=bound.revision + 1))


async def _drive_now(reach: Reach, broker: RouteBroker) -> None:
    for route, bound in bindings.for_connection(reach.connection.id):
        if bound.product != "drive":
            continue
        callback = await broker.route("google", route, reach.connection.id)
        updated = replace(bound, resources=(bindings.WHOLE_DRIVE,), callback_url=callback)
        if updated != bound:
            bindings.save(route, replace(updated, revision=bound.revision + 1))


async def _calendar(reach: Reach, broker: RouteBroker) -> None:
    calendars = await reach.call(lambda token: _own_calendars(reach, token))
    if calendars:
        await _channels(reach, broker, "calendar", tuple(calendars[:_MOST_CALENDARS]))


async def _calendars_now(reach: Reach, broker: RouteBroker) -> None:
    owned = tuple((await reach.call(lambda token: _own_calendars(reach, token)))[:_MOST_CALENDARS])
    for route, bound in bindings.for_connection(reach.connection.id):
        if bound.product != "calendar":
            continue
        callback = await broker.route("google", route, reach.connection.id)
        resources = owned if owned and set(owned) != set(bound.resources) else bound.resources
        updated = replace(bound, resources=resources, callback_url=callback)
        if updated != bound:
            bindings.save(route, replace(updated, revision=bound.revision + 1))


async def _drive(reach: Reach, broker: RouteBroker) -> None:
    await _channels(reach, broker, "drive", (bindings.WHOLE_DRIVE,))


async def remove(reach: Reach, broker: RouteBroker) -> None:
    """One push channel that won't stop at Google leaves the others stopped."""
    steps: list[Step] = []
    for route, bound in bindings.for_connection(reach.connection.id):
        if bound.product == "gmail":
            steps.append(_stop_gmail)
        steps += [
            partial(_stop_channel, product=bound.product, channel=channel)
            for channel in channels.for_route(route)
        ]
    await each(reach, broker, steps)


async def _stop_gmail(reach: Reach, broker: RouteBroker) -> None:
    await reach.call(lambda token: google.stop_gmail(reach.http, token))


async def _stop_channel(
    reach: Reach, broker: RouteBroker, *, product: bindings.Product, channel: channels.Channel
) -> None:
    await reach.call(lambda token: channels.stop(reach.http, token, product, channel))


async def _channels(
    reach: Reach, broker: RouteBroker, product: bindings.Product, resources: tuple[str, ...]
) -> None:
    route = secrets.token_hex(16)
    callback = await broker.route("google", route, reach.connection.id)
    bindings.save(route, bindings.Binding(reach.connection.id, product, resources, 1, callback))


async def _own_calendars(reach: Reach, token: str) -> list[str]:
    page = await google.request(
        reach.http,
        token,
        "GET",
        google.CALENDAR + "/users/me/calendarList",
        params={"minAccessRole": "owner", "maxResults": 250, "fields": "items(id,primary)"},
    )
    items = [cast(dict[str, Any], item) for item in page.get("items", []) if isinstance(item, dict)]
    items.sort(key=lambda item: not item.get("primary"))
    return [str(item["id"]) for item in items if item.get("id")]
