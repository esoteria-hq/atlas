"""Bounded per-binding Graph recovery owns cursors independently of Rolodex and other consumers."""

import json
import time
from typing import Any, cast

from atlas.api import (
    graph_calendar_versions,
    graph_calendar_wakes,
    graph_current,
    graph_delta_recovery,
    graph_lifecycle,
    graph_mail_recovery,
    graph_scoped_recovery,
    source_authority,
)
from atlas.api.graph_current import fingerprint as fingerprint
from atlas.api.source_health import ACCESS_CHANGED
from atlas.connections.graph_event_setup import allowed, maintain
from atlas.connections.reach import Reach
from atlas.integrations import graph_pages
from atlas.integrations.errors import ProviderError, provider_error
from atlas.integrations.graph_event_bindings import (
    Binding,
    for_connection,
    load,
    same_scope,
    transcript_push,
)
from atlas.store import gaps, observations, passed_over, source_positions, source_wakes
from atlas.store.db import transaction

# `maintain` renews a subscription inside its last day.
RENEW_WITHIN = 86400

# How long one pass reads resources, across all the account's subscriptions, before it keeps its
# place and lets the collector's 30-second budget end well (`source_observers._isolated`).
READ_FOR = 20.0


async def collect(original: Reach) -> None:
    if original.connection.provider != "microsoft":
        return
    # real clock: one pass's time limit, shared by every subscription it reads
    deadline = time.monotonic() + READ_FOR
    for route, accepted in for_connection(original.connection.id):
        if not await _binding(original, route, accepted, deadline):
            return


def position_key(route: str, bound: Binding) -> str:
    """Where a subscription's reading stands: one per route and binding revision."""
    return "graph:" + route + ":" + str(bound.revision)


async def _binding(original: Reach, route: str, accepted: Binding, deadline: float) -> bool:
    """One subscription's turn: kept up, and read when woken. False when the account can't be
    reached, or the pass's time ran out reading it, which ends this pass for every other
    subscription of it: the next pass reads on."""
    now = original.now()
    if accepted.product == "calendar":
        await _meeting_wakes(original, route, accepted)
    key = position_key(route, accepted)
    position = source_positions.find(original.using.database, original.connection.id, key)
    if (
        position
        and position.next_at > now
        and (
            position.problem
            or not source_wakes.due(original.using.database, original.connection.id, key)
        )
    ):
        # Nothing to read, but the subscription that tells Atlas of the next change is kept up.
        if (
            not position.problem
            and accepted.subscription_id
            and accepted.expires_at <= now + RENEW_WITHIN
        ):
            await _renew(original, route, accepted, key)
        return True

    def still(route: str = route, accepted: Binding = accepted) -> bool:
        return same_scope(load(route), accepted) and allowed(original, accepted)

    reach, authorize = source_authority.guarded(
        original.using,
        original.connection.id,
        observations.grants_of(original.connection),
        still,
        ACCESS_CHANGED,
    )
    if reach is None:
        return False
    generation = source_wakes.read(original.using.database, original.connection.id, key)
    try:
        authorize()
        demand = graph_lifecycle.pending(reach.using.database, reach.connection.id, key)
        bound = await maintain(reach, route, accepted, demand.marker if demand else None)
        graph_lifecycle.handled(reach.using.database, reach.connection.id, key, demand)
        accepted = bound
        page = await changes(reach, bound, position, key)
        authorize()
        if position is None and bound.product == "calendar":
            await graph_calendar_wakes.learn(reach, route, graph_delta_recovery.AHEAD)
        if not await _read_resources(reach, route, bound, key, page.resources, authorize, deadline):
            return False
        with transaction(reach.using.database):
            graph_scoped_recovery.save(reach, key, page, now)
            source_positions.save(
                reach.using.database,
                reach.connection.id,
                key,
                page.marker,
                page.cursor,
                now,
                again_at=now if page.cursor else source_positions.UNTIL_WOKEN,
                catchup=page.catchup,
            )
            source_wakes.finish(reach.using.database, reach.connection.id, key, generation, now)
    except ProviderError as error:
        source_positions.problem(
            original.using.database, original.connection.id, key, str(error), now
        )
    return True


async def _read_resources(
    reach: Reach,
    route: str,
    bound: Binding,
    key: str,
    resources: list[str],
    authorize: Any,
    deadline: float,
) -> bool:
    """Look at each resource of the page, past those a pass that ran out of time already looked
    at; whether the page was finished. Out of this pass's time, it keeps which it looked at: the
    wake stays due, so the next pass reads on from there instead of starting the page over."""
    database, now = reach.using.database, reach.now()
    resume_key = key + ":resume"
    # Which page this is, as `changes` left the position, so only the same page resumes.
    position = source_positions.find(database, reach.connection.id, key)
    page_id = json.dumps(
        [position.marker, position.cursor, position.catchup_marker] if position else None
    )
    held = source_positions.find(database, reach.connection.id, resume_key)
    kept = cast(dict[str, Any], json.loads(held.marker)) if held and held.marker else {}
    done: list[str] = list(kept.get("done", [])) if kept.get("page") == page_id else []
    looked = False
    for resource in resources:
        if resource in done:
            continue
        # real clock: a pass's time limit on one page
        if looked and time.monotonic() > deadline:
            source_positions.save(
                database,
                reach.connection.id,
                resume_key,
                json.dumps({"page": page_id, "done": done}),
                None,
                now,
                again_at=now,
            )
            return False
        if bound.product == "mail" and graph_current.atlas_send(
            database, reach.connection.id, resource
        ):
            _record_atlas_send(reach, route, bound, resource, now)
        else:
            await _observe(reach, route, bound, key, resource, authorize)
            looked = True
        done.append(resource)
    if held:
        source_positions.forget(database, reach.connection.id, resume_key)
    return True


async def _observe(
    reach: Reach, route: str, bound: Binding, key: str, resource: str, authorize: Any
) -> None:
    """One changed resource, read as it is now: an observation when its state is new."""
    now = reach.now()
    context = await graph_current.snapshot(reach, bound, resource)
    authorize()
    if context.get("ignored_mail"):
        graph_current.record_passed_over(reach, resource, context)
        return
    if bound.product == "calendar" and resource != bound.resource:
        graph_calendar_wakes.remember(
            reach,
            route,
            resource,
            context.get("current_event") or {},
            fingerprint(context),
        )
    change = (
        graph_calendar_versions.change(resource, context)
        if bound.product == "calendar" and resource != bound.resource
        else None
    )
    digest = fingerprint(change.seen if change else context)
    # A series' version is kept beside each occurrence's, so a series once seen is known.
    named = dict.fromkeys([resource, change.resource] if change else [resource])
    item_keys = [key + ":" + each for each in named]
    known = [
        source_positions.find(reach.using.database, reach.connection.id, item_key)
        for item_key in item_keys
    ]
    previous = known[0]
    # A new message whose notice already kept it is the same change, not a second one.
    same_message = (
        bound.product == "mail"
        and previous is None
        and observations.noticed(reach.using.database, "graph.mail", reach.connection.id, resource)
    )
    seen_before = any(found is not None and found.marker == digest for found in known)
    with transaction(reach.using.database):
        if not same_message and not seen_before:
            observations.receive(
                reach.using.database,
                observations.Observation(
                    cast(observations.ObservationSource, "graph." + bound.product),
                    reach.connection.id,
                    change.resource if change else resource,
                    "state:" + digest,
                    now,
                    {
                        "route": route,
                        "binding_revision": bound.revision,
                        "account_grants": observations.grants_of(reach.connection),
                        "complete_history": False,
                        **(change.context if change else {}),
                    },
                ),
                now,
            )
        for item_key in item_keys:
            source_positions.save(
                reach.using.database,
                reach.connection.id,
                item_key,
                digest,
                None,
                now,
                again_at=now,
            )


async def _renew(original: Reach, route: str, accepted: Binding, key: str) -> None:
    def still() -> bool:
        return same_scope(load(route), accepted) and allowed(original, accepted)

    reach, authorize = source_authority.guarded(
        original.using,
        original.connection.id,
        observations.grants_of(original.connection),
        still,
        ACCESS_CHANGED,
    )
    if reach is None:
        return
    try:
        authorize()
        await maintain(reach, route, accepted, None)
    except ProviderError as error:
        source_positions.problem(
            original.using.database, original.connection.id, key, str(error), original.now()
        )


async def _meeting_wakes(original: Reach, route: str, accepted: Binding) -> None:
    """Meetings coming near wake Atlas, whatever the binding's position (a clock, not a read)."""

    def still() -> bool:
        return same_scope(load(route), accepted) and allowed(original, accepted)

    reach, authorize = source_authority.guarded(
        original.using,
        original.connection.id,
        observations.grants_of(original.connection),
        still,
        ACCESS_CHANGED,
    )
    if reach is None:
        return
    held = source_positions.find(reach.using.database, reach.connection.id, "graph-wakes:" + route)
    if held and held.problem and held.next_at > reach.now():
        # A failing read waits its back-off before it is tried again, not on every pass.
        return
    try:
        await graph_calendar_wakes.collect(reach, route, accepted, authorize)
    except ProviderError as error:
        source_positions.problem(
            reach.using.database,
            reach.connection.id,
            "graph-wakes:" + route,
            str(error),
            reach.now(),
        )
        return
    if held:
        source_positions.forget(reach.using.database, reach.connection.id, "graph-wakes:" + route)


def _record_atlas_send(reach: Reach, route: str, bound: Binding, resource: str, now: float) -> None:
    """Atlas's own send is a handled receipt; its email.send receipt is the progress evidence."""
    observation = observations.Observation(
        "graph.mail",
        reach.connection.id,
        resource,
        "atlas-send",
        now,
        {
            "route": route,
            "binding_revision": bound.revision,
            "account_grants": observations.grants_of(reach.connection),
            "complete_history": False,
            "known_atlas_send": True,
        },
    )
    with transaction(reach.using.database):
        observations.receive(reach.using.database, observation, now)
        observations.cancel(reach.using.database, observation, why="Atlas's own send")


async def changes(
    reach: Reach, bound: Binding, position: source_positions.Position | None, key: str
) -> graph_mail_recovery.RecoveryPage:
    marker, cursor = (position.marker, position.cursor) if position else (None, None)
    if bound.product == "mail":
        return await graph_mail_recovery.read(reach, key, position)
    if transcript_push(bound):
        return graph_mail_recovery.RecoveryPage("push:v1", None, [])
    if bound.product in {"teams", "transcripts"}:
        return await graph_scoped_recovery.read(reach, bound, key, position)
    path, params = graph_delta_recovery.start(bound, reach.now())
    current_link = graph_delta_recovery.link(bound, marker, reach.now())
    response = await reach.call(
        lambda token: graph_pages.fetch(
            reach.http,
            token,
            cursor or current_link or path,
            None if cursor or current_link else params,
        )
    )
    if graph_pages.sync_lost(response):
        # Microsoft lost the sync: the items last seen are read again and the reader starts anew,
        # so others changed meanwhile may be missed. The Gap says so.
        gaps.record(
            reach.using.database,
            gaps.Gap(
                reach.connection.id,
                reach.connection.provider,
                bound.product,
                bound.resource,
                (position.last_observed_at if position else None) or reach.now(),
                reach.now(),
                "Microsoft lost the sync; only the items last seen were read again",
                "partly",
            ),
            now=reach.now(),
        )
        return graph_mail_recovery.RecoveryPage(
            None, None, graph_delta_recovery.known(reach, bound)
        )
    if response.is_error:
        raise provider_error("Microsoft", response)
    found = response.json()
    restarted = bool(marker) and (
        not (cursor or current_link) or bool(position and position.catchup_marker == "restart")
    )
    resources: list[str] = []
    if not marker and not cursor:
        passed_over.first_read(
            reach.using.database,
            reach.connection.id,
            reach.connection.provider,
            bound.product,
            bound.resource,
            now=reach.now(),
        )
    if marker:
        for item in found.get("value", []):
            if item.get("id"):
                resource = (
                    "me/events/"
                    if bound.product == "calendar"
                    else bound.resource.removesuffix("/root") + "/items/"
                ) + str(item["id"])
                if not restarted or source_positions.find(
                    reach.using.database, reach.connection.id, key + ":" + resource
                ):
                    resources.append(resource)
    following = found.get("@odata.nextLink")
    return graph_mail_recovery.RecoveryPage(
        graph_delta_recovery.marker(bound, found, marker, reach.now()),
        following,
        resources,
        (reach.now(), reach.now(), "restart") if restarted and following else None,
    )
