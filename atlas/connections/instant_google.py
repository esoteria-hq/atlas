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

# The most calendars one binding watches (`google_event_bindings.validate`).
_MOST_CALENDARS = 64


async def install(reach: Reach, broker: RouteBroker) -> None:
    """Each product on its own: one that can't be set up leaves the others set up, and the first
    failure is raised once they've all been tried."""
    present = {bound.product for _route, bound in bindings.for_connection(reach.connection.id)}
    steps: list[Step] = [
        step
        for product, step in (
            ("Gmail", _gmail),
            ("Calendar", _calendar),
            ("Drive", _drive),
        )
        if reach.allows(product) and product.lower() not in present
    ]
    for product, step in (
        ("Gmail", _gmail_now),
        ("Calendar", _calendars_now),
        ("Drive", _drive_now),
    ):
        if reach.allows(product) and product.lower() in present:
            steps.append(step)
    await each(reach, broker, steps)


async def _gmail(reach: Reach, broker: RouteBroker) -> None:
    connection, route = reach.connection.id, secrets.token_hex(16)
    door = await reach.call(lambda token: broker.gmail(route, connection, token))
    bindings.save(
        route,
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
        if bound.product == "drive" and bound.resources != (bindings.WHOLE_DRIVE,):
            bindings.save(
                route,
                replace(bound, resources=(bindings.WHOLE_DRIVE,), revision=bound.revision + 1),
            )


async def _calendar(reach: Reach, broker: RouteBroker) -> None:
    calendars = await reach.call(lambda token: _own_calendars(reach, token))
    if calendars:
        await _channels(reach, broker, "calendar", tuple(calendars[:_MOST_CALENDARS]))


async def _calendars_now(reach: Reach, broker: RouteBroker) -> None:
    """The calendars the rep owns now: one gained or lost since setup changes the binding, whose
    new revision the observers set up channels for (and stop the old ones)."""
    owned = tuple((await reach.call(lambda token: _own_calendars(reach, token)))[:_MOST_CALENDARS])
    for route, bound in bindings.for_connection(reach.connection.id):
        if bound.product == "calendar" and owned and set(owned) != set(bound.resources):
            bindings.save(route, replace(bound, resources=owned, revision=bound.revision + 1))


async def _drive(reach: Reach, broker: RouteBroker) -> None:
    await _channels(reach, broker, "drive", (bindings.WHOLE_DRIVE,))


async def remove(reach: Reach, broker: RouteBroker) -> None:
    """Gmail stops posting; each push channel is stopped at Google, one that won't stop leaving
    the others stopped."""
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
    """The calendars the rep owns, their primary first."""
    page = await google.request(
        reach.http,
        token,
        "GET",
        google.CALENDAR + "/users/me/calendarList",
        params={"minAccessRole": "owner", "maxResults": 250},
    )
    items = [cast(dict[str, Any], item) for item in page.get("items", []) if isinstance(item, dict)]
    items.sort(key=lambda item: not item.get("primary"))
    return [str(item["id"]) for item in items if item.get("id")]
