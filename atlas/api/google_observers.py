"""Gmail's watch and Calendar and Drive push channels, kept up; each resource is read from its own
incremental cursor when Google tells Atlas it changed, once as the engine starts, or after a quiet
quarter hour with no notice (`quiet_sources`)."""

import json
import secrets
import sqlite3
import time
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, cast

import httpx

from atlas.api import (
    drive_changes,
    drive_comments,
    google_calendar_pages,
    google_calendar_versions,
    google_calendar_wakes,
    google_current,
    source_authority,
)
from atlas.api.source_health import ACCESS_CHANGED
from atlas.connections.reach import Reach
from atlas.integrations import google_channel_bindings as channels
from atlas.integrations import google_event_bindings as bindings
from atlas.integrations import google_observation as google
from atlas.integrations.errors import ProviderError
from atlas.store import gaps, observations, passed_over, source_positions, source_wakes
from atlas.store.db import transaction

PRODUCT_NAMES = {
    "gmail": "Gmail",
    "calendar": "Calendar",
    "drive": "Drive",
}

UNTOLD_CALENDAR = "untold:calendar"
UNTOLD_DRIVE = "untold:drive"
UNTOLD_ROUTES = frozenset({UNTOLD_CALENDAR, UNTOLD_DRIVE})
UNTOLD_CALENDAR_EVERY = 300.0
UNTOLD_DRIVE_EVERY = 300.0


def untold_binding(connection_id: str, route: str) -> bindings.Binding | None:
    """Synthetic binding for untold self-hosted Google Calendar or Drive cursor polling."""
    if route == UNTOLD_CALENDAR:
        return bindings.Binding(connection_id, "calendar", ("primary",), 1, callback_url=None)
    if route == UNTOLD_DRIVE:
        return bindings.Binding(
            connection_id, "drive", (bindings.WHOLE_DRIVE,), 1, callback_url=None
        )
    return None


def position_key(route: str, resource: str) -> str:
    return "google:" + route + ":" + resource


# How long one pass reads a page's items before it keeps its place and lets the collector's
# 30-second budget end well (`source_observers._isolated`).
READ_FOR = 20.0


async def collect(original: Reach) -> None:
    if original.connection.provider != "google":
        return
    bound_list = bindings.for_connection(original.connection.id)
    for route, accepted in bound_list:
        if not original.allows(PRODUCT_NAMES[accepted.product]):
            continue

        def still(route: str = route, accepted: bindings.Binding = accepted) -> bool:
            return bindings.load(route) == accepted

        reach, authorize = source_authority.guarded(
            original.using,
            original.connection.id,
            observations.grants_of(original.connection),
            still,
            ACCESS_CHANGED,
        )
        if reach is None:
            return
        if accepted.product == "gmail":
            try:
                await _gmail_watch(reach, route, accepted, authorize)
            except ProviderError as error:
                source_positions.problem(
                    reach.using.database,
                    reach.connection.id,
                    "google-watch:" + route,
                    str(error),
                    reach.now(),
                )
            continue
        if accepted.product == "calendar":
            await _wakes(reach, route, accepted, authorize)
        for resource in accepted.resources:
            try:
                await _resource(reach, route, accepted, resource, authorize)
            except ProviderError as error:
                source_positions.problem(
                    reach.using.database,
                    reach.connection.id,
                    position_key(route, resource),
                    str(error),
                    reach.now(),
                )
    if not bound_list:
        await _collect_untold(original)


async def _collect_untold(original: Reach) -> None:
    untold_targets = (
        ("calendar", UNTOLD_CALENDAR, UNTOLD_CALENDAR_EVERY),
        ("drive", UNTOLD_DRIVE, UNTOLD_DRIVE_EVERY),
    )
    for product, route, rest_every in untold_targets:
        if not original.allows(PRODUCT_NAMES[product]):
            continue
        accepted = untold_binding(original.connection.id, route)
        if accepted is None:
            continue

        def still(
            product: str = product,
            connection_id: str = original.connection.id,
        ) -> bool:
            return original.allows(PRODUCT_NAMES[product]) and not bindings.for_connection(
                connection_id
            )

        reach, authorize = source_authority.guarded(
            original.using,
            original.connection.id,
            observations.grants_of(original.connection),
            still,
            ACCESS_CHANGED,
        )
        if reach is None:
            return
        if product == "calendar":
            await _wakes(reach, route, accepted, authorize)
        for resource in accepted.resources:
            try:
                await _resource(reach, route, accepted, resource, authorize, rest_every=rest_every)
            except ProviderError as error:
                source_positions.problem(
                    reach.using.database,
                    reach.connection.id,
                    position_key(route, resource),
                    str(error),
                    reach.now(),
                )


async def _wakes(reach: Reach, route: str, accepted: bindings.Binding, authorize: Any) -> None:
    key = "google-wakes:" + route
    held = source_positions.find(reach.using.database, reach.connection.id, key)
    if held and held.next_at > reach.now():
        return
    try:
        await google_calendar_wakes.collect(reach, route, accepted, authorize)
    except ProviderError as error:
        source_positions.problem(
            reach.using.database, reach.connection.id, key, str(error), reach.now()
        )
        return
    if held:
        source_positions.forget(reach.using.database, reach.connection.id, key)


async def _gmail_watch(
    reach: Reach, route: str, accepted: bindings.Binding, authorize: Any
) -> None:
    database, now = reach.using.database, reach.now()
    key = "google-watch:" + route
    position = source_positions.find(database, reach.connection.id, key)
    current = bool(
        position
        and not position.problem
        and position.marker
        and json.loads(position.marker).get("binding_revision") == accepted.revision
    )
    if position and position.next_at > now and (position.problem or current):
        return
    result = await reach.call(
        lambda token: google.watch_gmail(reach.http, token, accepted.topic or "")
    )
    authorize()
    result["binding_revision"] = accepted.revision
    expiration = int(result["expiration"]) / 1000
    with transaction(database):
        source_positions.save(
            database,
            reach.connection.id,
            key,
            json.dumps(result),
            None,
            now,
            again_at=min(now + 86400, expiration - 3600),
        )
        if not current:
            database.execute(
                "UPDATE source_positions SET next_at=MIN(next_at,?) "
                "WHERE connection_id=? AND product='mail'",
                (now, reach.connection.id),
            )


async def _resource(
    reach: Reach,
    route: str,
    accepted: bindings.Binding,
    resource: str,
    authorize: Any,
    *,
    rest_every: float | None = None,
) -> None:
    database, now = reach.using.database, reach.now()
    key = position_key(route, resource)
    position = source_positions.find(database, reach.connection.id, key)
    if (
        position
        and position.next_at > now
        and not source_wakes.due(database, reach.connection.id, key)
    ):
        if accepted.product in {"calendar", "drive"} and accepted.callback_url:
            await _keep_channel(reach, route, accepted, resource, position.marker, authorize)
        return
    generation = source_wakes.read(database, reach.connection.id, key)
    marker, cursor = (position.marker, position.cursor) if position else (None, None)
    page_id = json.dumps([marker, cursor])
    if accepted.product == "calendar":
        page, next_marker, catchup = await google_calendar_pages.read(reach, resource, position)
        read = _Page(
            [str(item["id"]) for item in page.get("items", [])],
            page.get("nextPageToken"),
            marker,
            next_marker,
            catchup,
        )
    elif rest_every is not None and position is None:
        start_token = await reach.call(lambda token: google.drive_start(reach.http, token))
        authorize()
        with transaction(database):
            passed_over.first_read(
                database,
                reach.connection.id,
                reach.connection.provider,
                "drive",
                resource,
                now=now,
            )
            source_positions.save(
                database,
                reach.connection.id,
                key,
                start_token,
                None,
                now,
                again_at=now + rest_every,
            )
            source_wakes.finish(database, reach.connection.id, key, generation, now)
        return
    else:
        read = await _drive_page(reach, resource, position, marker, cursor)
    authorize()
    quiet = accepted.product == "calendar" and (position is None or position.marker is None)
    if not await _read_items(
        reach, route, accepted, resource, authorize, read.items, (key, page_id), quiet
    ):
        return
    with transaction(database):
        if quiet:
            passed_over.first_read(
                database,
                reach.connection.id,
                reach.connection.provider,
                "calendar",
                resource,
                now=now,
            )
        passed_over.record(database, read.passed, now=now)
        if read.gap is not None:
            gaps.record(database, read.gap, now=now)
        source_positions.save(
            database,
            reach.connection.id,
            key,
            read.marker if read.cursor else read.next_marker,
            read.cursor,
            now,
            again_at=(
                now
                if read.cursor
                else (now + rest_every if rest_every is not None else source_positions.UNTIL_WOKEN)
            ),
            catchup=read.catchup,
        )
        source_wakes.finish(database, reach.connection.id, key, generation, now)
    if accepted.product in {"calendar", "drive"} and accepted.callback_url:
        await _keep_channel(reach, route, accepted, resource, read.next_marker, authorize)


@dataclass(frozen=True)
class _Page:
    items: list[str]
    cursor: str | None
    marker: str | None
    next_marker: str | None
    catchup: tuple[float, float, str] | None = None
    passed: list[passed_over.PassedOver] = field(default_factory=list[passed_over.PassedOver])
    gap: gaps.Gap | None = None


async def _drive_page(
    reach: Reach,
    resource: str,
    position: source_positions.Position | None,
    marker: str | None,
    cursor: str | None,
) -> _Page:
    """A page of Drive's changes. When Google lets the change token expire, the changes since the
    last read are gone with it."""
    now = reach.now()
    if marker is None:
        marker = await reach.call(lambda token: google.drive_start(reach.http, token))
    page = await reach.call(
        lambda token: google.drive_page(reach.http, token, str(cursor or marker))
    )
    whole = resource == bindings.WHOLE_DRIVE
    gap = None
    if page.get("expired"):
        marker = await reach.call(lambda token: google.drive_start(reach.http, token))
        since = (position.last_observed_at if position else None) or now
        changed, more = (
            await reach.call(lambda token: google.drive_modified_since(reach.http, token, since))
            if whole
            else ([resource], False)
        )
        gap = gaps.Gap(
            reach.connection.id,
            reach.connection.provider,
            "drive",
            resource,
            since,
            now,
            "Google's Drive change token expired",
            "partly" if more else "yes",
        )
        page: dict[str, Any] = {
            "newStartPageToken": marker,
            "changes": [{"fileId": each} for each in changed],
        }
    changes = cast(list[dict[str, Any]], page.get("changes", []))
    # A shared drive's own change (changeType "drive") names no file and is passed over.
    passed = [
        passed_over.PassedOver(
            reach.connection.id,
            reach.connection.provider,
            "drive",
            f"{change.get('driveId') or ''}:{change.get('time') or ''}",
            now,
            "shared_drive",
            container=str(change.get("driveId") or ""),
            title=str(cast(dict[str, Any], change.get("drive") or {}).get("name") or ""),
        )
        for change in changes
        if "fileId" not in change
    ]
    following, next_start = page.get("nextPageToken"), page.get("newStartPageToken")
    return _Page(
        [
            str(change["fileId"])
            for change in changes
            if "fileId" in change and (whole or str(change["fileId"]) == resource)
        ],
        str(following) if following else None,
        marker,
        str(next_start) if next_start else marker,
        passed=passed,
        gap=gap,
    )


async def _read_items(
    reach: Reach,
    route: str,
    accepted: bindings.Binding,
    resource: str,
    authorize: Any,
    items: list[str],
    place: tuple[str, str],
    quiet: bool,
) -> bool:
    database, now = reach.using.database, reach.now()
    key, page_id = place
    resume_key = key + ":resume"
    held = source_positions.find(database, reach.connection.id, resume_key)
    done = cast(dict[str, Any], json.loads(held.marker)) if held and held.marker else {}
    start = int(done.get("done", 0)) if done.get("page") == page_id else 0
    deadline = time.monotonic() + READ_FOR  # real clock: a pass's time limit on one page
    for index, item in enumerate(items):
        if index < start:
            continue
        # real clock: a pass's time limit on one page
        if index > start and time.monotonic() > deadline:
            source_positions.save(
                database,
                reach.connection.id,
                resume_key,
                json.dumps({"page": page_id, "done": index}),
                None,
                now,
                again_at=now,
            )
            return False
        await _observe(reach, route, accepted, resource, item, authorize, quiet=quiet)
    if held:
        source_positions.forget(database, reach.connection.id, resume_key)
    return True


async def _observe(
    reach: Reach,
    route: str,
    accepted: bindings.Binding,
    resource: str,
    item: str,
    authorize: Any,
    *,
    quiet: bool = False,
) -> None:
    database, now = reach.using.database, reach.now()
    current = await google_current.snapshot(reach, accepted.product, resource, item)
    comments = (
        await drive_comments.read(reach, item, current)
        if accepted.product == "drive"
        else drive_comments.UNREAD
    )
    if comments.read_to is not None:
        current["comments_read_to"] = comments.read_to
    authorize()
    change = (
        await _calendar_change(reach, resource, item, current)
        if accepted.product == "calendar"
        else None
    )
    version = (
        str(accepted.revision)
        + ":"
        + google_current.fingerprint(change.seen if change else current)
    )
    earlier: dict[str, object] = {}
    if accepted.product == "calendar":
        if was := google_calendar_wakes.previous_start(reach, route, resource, item, current):
            earlier["previous_start"] = was
        google_calendar_wakes.remember(reach, route, resource, item, current, version)
    events = dict.fromkeys([item, change.event] if change else [item])
    keys = [position_key(route, resource) + ":item:" + event for event in events]
    known = [source_positions.find(database, reach.connection.id, key) for key in keys]
    if known[0] and known[0].marker == version:
        return
    if quiet or any(previous and previous.marker == version for previous in known):
        with transaction(database):
            _keep_versions(database, reach.connection.id, keys, version, now)
        return
    if accepted.product == "drive" and (
        changed := drive_changes.since_last_read(database, reach.connection.id, item, current)
    ):
        earlier["since_last_read"] = changed
    if comments.new:
        earlier["new_comments"] = comments.new
    context: dict[str, object] = {
        **earlier,
        **current,
        **(change.context if change else {}),
        "route": route,
        "binding_revision": accepted.revision,
        "selected_resource": resource,
        "item": item,
        "account_grants": observations.grants_of(reach.connection),
    }
    with transaction(database):
        observations.receive(
            database,
            observations.Observation(
                cast(observations.ObservationSource, "google." + accepted.product),
                reach.connection.id,
                change.resource if change else item,
                version,
                now,
                context,
            ),
            now,
        )
        _keep_versions(database, reach.connection.id, keys, version, now)


def _keep_versions(
    database: sqlite3.Connection, connection_id: str, keys: list[str], version: str, now: float
) -> None:
    for key in keys:
        source_positions.save(
            database, connection_id, key, version, None, now, again_at=source_positions.UNTIL_WOKEN
        )


async def _calendar_change(
    reach: Reach, calendar: str, item: str, current: dict[str, Any]
) -> google_calendar_versions.CalendarChange:
    event = cast(dict[str, Any], current.get("current_resource") or {})
    series = event.get("recurringEventId")
    cancelled = False
    if event.get("status") == "cancelled" and isinstance(series, str) and series:
        whole = await google_current.snapshot(reach, "calendar", calendar, series, fields="status")
        held = cast(dict[str, Any], whole.get("current_resource") or {})
        cancelled = bool(whole.get("source_absent")) or held.get("status") == "cancelled"
    return google_calendar_versions.change(calendar, item, current, series_cancelled=cancelled)


async def _keep_channel(
    reach: Reach,
    route: str,
    accepted: bindings.Binding,
    resource: str,
    marker: str | None,
    authorize: Any,
) -> None:
    database, key = reach.using.database, "google-channel:" + route + ":" + resource
    held = source_positions.find(database, reach.connection.id, key)
    if held and held.problem and held.next_at > reach.now():
        return
    try:
        await _watch_channel(reach, route, accepted, resource, marker, authorize)
    except ProviderError as error:
        source_positions.problem(database, reach.connection.id, key, str(error), reach.now())
        return
    if held:
        source_positions.forget(database, reach.connection.id, key)


async def _watch_channel(
    reach: Reach,
    route: str,
    accepted: bindings.Binding,
    resource: str,
    marker: str | None,
    authorize: Any,
) -> None:
    now = reach.now()
    previous = [
        channel
        for channel in channels.for_route(route)
        if channel.resource == resource
        and channel.expires_at > now + 3600
        and channel.binding_revision == accepted.revision
        and channel.connection_id == accepted.connection_id
    ]
    if previous:
        return
    channel_id, token = secrets.token_hex(16), secrets.token_urlsafe(32)
    result = await reach.call(
        lambda access: google.watch_channel(
            reach.http,
            access,
            accepted.product,
            resource,
            {
                "id": channel_id,
                "type": "web_hook",
                "address": accepted.callback_url,
                "token": token,
                "expiration": str(int((now + 6 * 86400) * 1000)),
            },
            marker,
        )
    )
    authorize()
    channels.save(
        channels.Channel(
            channel_id,
            route,
            resource,
            str(result["resourceId"]),
            token,
            int(result["expiration"]) / 1000,
            accepted.connection_id,
            accepted.revision,
        )
    )
    for old in channels.for_route(route):
        if old.id != channel_id and old.resource == resource and old.expires_at > now:
            # A superseded channel keeps posting until Google is told to stop it.
            with suppress(ProviderError, httpx.HTTPError):
                await reach.call(
                    lambda access, old=old: channels.stop(reach.http, access, accepted.product, old)
                )
            channels.remove(old.id)
        elif old.expires_at <= now:
            channels.remove(old.id)
