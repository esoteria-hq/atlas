"""Outlook mail and calendar, OneDrive and Teams telling Atlas of a change: a Graph subscription,
made with the user's own sign-in, for each to a route of the profile's own."""

import secrets
from dataclasses import replace
from functools import partial
from typing import Any, cast

from atlas.connections.graph_event_setup import configure
from atlas.connections.instant_steps import each
from atlas.connections.reach import Reach
from atlas.integrations import graph_pages, graph_subscriptions
from atlas.integrations.graph_event_bindings import Binding, GraphProduct, for_connection
from atlas.integrations.route_broker import RouteBroker
from atlas.integrations.url_parts import segment


async def install(reach: Reach, broker: RouteBroker) -> None:
    """Set up each product independently; an unavailable drive never blocks Outlook or Teams."""
    await each(reach, broker, [_mail, _calendar, _drive, _chats, _channels, _transcripts])


async def install_mail(reach: Reach, broker: RouteBroker) -> None:
    await _mail(reach, broker)


async def install_calendar(reach: Reach, broker: RouteBroker) -> None:
    await _calendar(reach, broker)


async def install_drive(reach: Reach, broker: RouteBroker) -> None:
    await _drive(reach, broker)


async def install_teams(reach: Reach, broker: RouteBroker) -> None:
    await each(reach, broker, [_chats, _channels, _transcripts])


async def _missing(
    reach: Reach, broker: RouteBroker, *, product: GraphProduct, resource: str
) -> None:
    existing = [
        (route, bound)
        for route, bound in for_connection(reach.connection.id)
        if bound.resource == resource
    ]
    if existing:
        for route, bound in existing:
            callback = await broker.route("graph", route, reach.connection.id)
            if callback != bound.notification_url:
                await configure(
                    reach,
                    route,
                    replace(bound, notification_url=callback, revision=bound.revision + 1),
                )
        return
    await _subscribe(reach, broker, product=product, resource=resource)


async def _subscribe(
    reach: Reach, broker: RouteBroker, *, product: GraphProduct, resource: str
) -> None:
    route = secrets.token_hex(16)
    callback = await broker.route("graph", route, reach.connection.id)
    bound = Binding(
        reach.connection.id,
        resource,
        product,
        secrets.token_urlsafe(48),
        "",
        1,
        callback,
        0.0,
        own_drive=product == "drive",
    )
    await configure(reach, route, bound)


async def remove(reach: Reach, broker: RouteBroker) -> None:
    """One subscription that won't go at Graph leaves the others deleted."""
    await each(
        reach,
        broker,
        [
            partial(_unsubscribe, subscription=bound.subscription_id)
            for _route, bound in for_connection(reach.connection.id)
            if bound.subscription_id
        ],
    )


async def _unsubscribe(reach: Reach, broker: RouteBroker, *, subscription: str) -> None:
    await reach.call(lambda token: graph_subscriptions.delete(reach.http, token, subscription))


async def _mail(reach: Reach, broker: RouteBroker) -> None:
    if reach.allows("mail"):
        await _missing(reach, broker, product="mail", resource="me/messages")


async def _calendar(reach: Reach, broker: RouteBroker) -> None:
    if reach.allows("calendar"):
        await _missing(reach, broker, product="calendar", resource="me/events")


async def _drive(reach: Reach, broker: RouteBroker) -> None:
    if reach.allows("files"):
        drive = await _get(reach, "/me/drive", {"$select": "id"})
        if drive.get("id"):
            await _missing(reach, broker, product="drive", resource=f"drives/{drive['id']}/root")


def _grants(reach: Reach) -> set[str]:
    return {scope.removeprefix("https://graph.microsoft.com/") for scope in reach.connection.scopes}


async def _chats(reach: Reach, broker: RouteBroker) -> None:
    if _grants(reach) & {"Chat.Read", "Chat.ReadWrite"}:
        await each(
            reach,
            broker,
            [
                partial(_missing, product="teams", resource=f"chats/{chat}/messages")
                for chat in await _collection(reach, "/me/chats")
            ],
        )


async def _channels(reach: Reach, broker: RouteBroker) -> None:
    if "ChannelMessage.Read.All" in _grants(reach):
        await each(
            reach,
            broker,
            [partial(_team, team=team) for team in await _collection(reach, "/me/joinedTeams")],
        )


async def _team(reach: Reach, broker: RouteBroker, *, team: str) -> None:
    await each(
        reach,
        broker,
        [
            partial(
                _missing,
                product="teams",
                resource=f"teams/{team}/channels/{channel}/messages",
            )
            for channel in await _collection(reach, f"/teams/{segment(team)}/channels")
        ],
    )


async def _transcripts(reach: Reach, broker: RouteBroker) -> None:
    if "OnlineMeetingTranscript.Read.All" not in _grants(reach):
        return
    me = await _get(reach, "/me", {"$select": "id"})
    if not me.get("id"):
        raise ValueError("Microsoft did not identify the user for transcript notices.")
    await _missing(
        reach,
        broker,
        product="transcripts",
        resource=f"users/{me['id']}/onlineMeetings/getAllTranscripts",
    )


async def _collection(reach: Reach, path: str) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    where = path
    while where:
        if where in seen:
            raise ValueError("Microsoft repeated a conversation page.")
        seen.add(where)
        page = await _get(
            reach, where, {"$select": "id", "$top": graph_pages.PAGE} if where == path else None
        )
        found.extend(_ids(page))
        where = str(page.get("@odata.nextLink") or "")
    return list(dict.fromkeys(found))


async def _get(reach: Reach, path: str, params: dict[str, Any] | None) -> dict[str, Any]:
    return await reach.call(lambda token: graph_pages.get(reach.http, token, path, params))


def _ids(page: dict[str, Any]) -> list[str]:
    items = page.get("value", [])
    return [
        str(cast(dict[str, Any], item)["id"])
        for item in cast(list[object], items if isinstance(items, list) else [])
        if isinstance(item, dict) and cast(dict[str, Any], item).get("id")
    ]
