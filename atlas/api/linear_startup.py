"""Startup-only Linear issue catch-up keeps a frozen updated-at window across durable pages."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Any, cast

from atlas.api import linear_read_versions, quiet_sources, source_authority
from atlas.api.contracts.linear_events import LinearIssueEvent
from atlas.connections.reach import Reach
from atlas.integrations import linear, linear_events
from atlas.integrations.errors import ProviderError
from atlas.store import connections, observations, passed_over, source_positions, source_wakes
from atlas.store import linear_events as receipts
from atlas.store.db import transaction

QUERY = """query AtlasStartupIssues($after: String, $filter: IssueFilter) {
  issues(first: 50, after: $after, filter: $filter, includeArchived: true, orderBy: updatedAt) {
    nodes { id updatedAt team { id } project { id } assignee { id } creator { id }
      subscribers(first: 50) { nodes { id } } }
    pageInfo { hasNextPage endCursor }
  }
}"""


UNTOLD_ROUTE = "untold:linear"
UNTOLD_KEY = "linear:untold"


def key(route: str) -> str:
    return "startup:linear:" + route


def untold_binding(account: connections.Connection) -> linear_events.Binding | None:
    """Synthetic ambient binding for untold self-hosted Linear issue cursor polling."""
    member_id = account.member_id
    if (
        account.provider != "linear"
        or account.state != "connected"
        or "read" not in account.scopes
        or not member_id
    ):
        return None
    return linear_events.Binding(
        connection_id=account.id,
        routine_id="",
        revision=1,
        team_id="",
        actions=("create", "update"),
        secret="",
        ambient=True,
        member_id=member_id,
    )


async def collect(original: Reach) -> None:
    if original.connection.provider != "linear":
        return
    database, now = original.using.database, original.now()
    routes = linear_events.routes_for_connection(original.connection.id)
    has_ambient = False
    for route, bound in routes:
        if not bound.ambient or not bound.member_id:
            continue
        has_ambient = True
        product = key(route)
        position = source_positions.find(database, bound.connection_id, product)
        if position and position.next_at > now:
            continue
        if position is None:
            with transaction(database):
                passed_over.first_read(
                    database, bound.connection_id, "linear", "linear", route, now=now
                )
                source_positions.save(
                    database,
                    bound.connection_id,
                    product,
                    str(now),
                    None,
                    now,
                    again_at=source_positions.UNTIL_WOKEN,
                )
                source_wakes.finish(
                    database,
                    bound.connection_id,
                    product,
                    source_wakes.read(database, bound.connection_id, product),
                    now,
                )
            continue

        def still(route: str = route, bound: linear_events.Binding = bound) -> bool:
            return linear_events.load(route) == bound

        reach, authorize = source_authority.guarded(
            original.using,
            bound.connection_id,
            observations.grants_of(original.connection),
            still,
            "The Linear startup coverage changed.",
        )
        if reach is None:
            return
        try:
            await _page(reach, route, bound, product, position)
            authorize()
        except ProviderError as error:
            source_positions.problem(database, bound.connection_id, product, str(error), now)
    if not has_ambient:
        await _collect_untold(original)


async def _collect_untold(original: Reach) -> None:
    bound = untold_binding(original.connection)
    if bound is None:
        return
    database, now = original.using.database, original.now()
    position = source_positions.find(database, bound.connection_id, UNTOLD_KEY)
    if (
        position
        and position.next_at > now
        and not source_wakes.due(database, bound.connection_id, UNTOLD_KEY)
    ):
        return
    if position is None:
        with transaction(database):
            passed_over.first_read(
                database, bound.connection_id, "linear", "linear", UNTOLD_ROUTE, now=now
            )
            source_positions.save(
                database,
                bound.connection_id,
                UNTOLD_KEY,
                str(now),
                None,
                now,
                again_at=now + quiet_sources.READ_UNTOLD_LINEAR_EVERY,
            )
            source_wakes.finish(
                database,
                bound.connection_id,
                UNTOLD_KEY,
                source_wakes.read(database, bound.connection_id, UNTOLD_KEY),
                now,
            )
        return

    def still(connection_id: str = bound.connection_id) -> bool:
        return not any(
            b.ambient and b.member_id
            for _r, b in linear_events.routes_for_connection(connection_id)
        )

    reach, authorize = source_authority.guarded(
        original.using,
        bound.connection_id,
        observations.grants_of(original.connection),
        still,
        "The Linear coverage changed.",
    )
    if reach is None:
        return
    try:
        await _untold_page(reach, bound, position)
        authorize()
    except ProviderError as error:
        source_positions.problem(database, bound.connection_id, UNTOLD_KEY, str(error), now)


async def _untold_page(
    reach: Reach, bound: linear_events.Binding, position: source_positions.Position
) -> None:
    database, now = reach.using.database, reach.now()
    after = (
        position.catchup_after
        if position.catchup_after is not None
        else float(position.marker or now)
    )
    before = position.catchup_before if position.catchup_before is not None else now
    generation = (
        int(position.catchup_marker)
        if position.catchup_marker
        else source_wakes.read(database, bound.connection_id, UNTOLD_KEY)
    )
    member = {"id": {"eq": bound.member_id}}
    where = {
        "updatedAt": {"gte": _iso(after), "lte": _iso(before)},
        "or": [{"assignee": member}, {"creator": member}, {"subscribers": {"some": member}}],
    }
    result = await reach.call(
        lambda token: linear.request(
            reach.http,
            reach.presents(token),
            QUERY,
            {"after": position.cursor, "filter": where},
        )
    )
    if not source_authority.permits(reach):
        return
    raw_page: object = result.get("issues")
    if not isinstance(raw_page, dict):
        raise ProviderError("failed", "Linear returned an incomplete page.")
    page = cast(dict[str, Any], raw_page)
    if not isinstance(page.get("nodes"), list):
        raise ProviderError("failed", "Linear returned an incomplete page.")
    info = cast(dict[str, Any], page.get("pageInfo") or {})
    cursor = str(info["endCursor"]) if info.get("hasNextPage") and info.get("endCursor") else None
    if info.get("hasNextPage") and not cursor:
        raise ProviderError("failed", "Linear omitted its continuation; the pass will retry.")
    for issue in cast(list[dict[str, Any]], page["nodes"]):
        if linear_read_versions.seen(reach, UNTOLD_ROUTE, bound, issue):
            continue
        issue_id = str(issue["id"])
        updated_at = str(issue["updatedAt"])
        changed = datetime.fromisoformat(updated_at.replace("Z", "+00:00")).timestamp()
        current = await reach.linear().issue(reach, issue_id)
        if not source_authority.permits(reach):
            return
        observations.receive(
            database,
            observations.Observation(
                "linear.issue",
                reach.connection.id,
                issue_id,
                f"untold:{issue_id}:{updated_at}",
                changed,
                {
                    "route": UNTOLD_ROUTE,
                    "binding_revision": bound.revision,
                    "current_issue": current,
                    "account_grants": observations.grants_of(reach.connection),
                },
            ),
            now,
        )
    with transaction(database):
        source_positions.save(
            database,
            bound.connection_id,
            UNTOLD_KEY,
            str(before) if cursor is None else position.marker,
            cursor,
            now,
            again_at=now if cursor else now + quiet_sources.READ_UNTOLD_LINEAR_EVERY,
            catchup=(after, before, str(generation)) if cursor else None,
        )
        if cursor is None:
            source_wakes.finish(database, bound.connection_id, UNTOLD_KEY, generation, now)


async def _page(
    reach: Reach,
    route: str,
    bound: linear_events.Binding,
    product: str,
    position: source_positions.Position,
) -> None:
    database, now = reach.using.database, reach.now()
    after = (
        position.catchup_after
        if position.catchup_after is not None
        else float(position.marker or now)
    )
    before = position.catchup_before if position.catchup_before is not None else now
    generation = (
        int(position.catchup_marker)
        if position.catchup_marker
        else source_wakes.read(database, bound.connection_id, product)
    )
    member = {"id": {"eq": bound.member_id}}
    where = {
        "updatedAt": {"gte": _iso(after), "lte": _iso(before)},
        "or": [{"assignee": member}, {"creator": member}, {"subscribers": {"some": member}}],
    }
    result = await reach.call(
        lambda token: linear.request(
            reach.http,
            reach.presents(token),
            QUERY,
            {"after": position.cursor, "filter": where},
        )
    )
    if linear_events.load(route) != bound or not source_authority.permits(reach):
        return
    raw_page: object = result.get("issues")
    if not isinstance(raw_page, dict):
        raise ProviderError("failed", "Linear returned an incomplete startup page.")
    page = cast(dict[str, Any], raw_page)
    if not isinstance(page.get("nodes"), list):
        raise ProviderError("failed", "Linear returned an incomplete startup page.")
    info = cast(dict[str, Any], page.get("pageInfo") or {})
    cursor = str(info["endCursor"]) if info.get("hasNextPage") and info.get("endCursor") else None
    if info.get("hasNextPage") and not cursor:
        raise ProviderError(
            "failed", "Linear omitted its startup continuation; the pass will retry."
        )
    with transaction(database):
        for issue in cast(list[dict[str, Any]], page["nodes"]):
            _receive(reach, route, bound, issue, generation)
        source_positions.save(
            database,
            bound.connection_id,
            product,
            str(before) if cursor is None else position.marker,
            cursor,
            now,
            again_at=now if cursor else source_positions.UNTIL_WOKEN,
            catchup=(after, before, str(generation)) if cursor else None,
        )
        if cursor is None:
            source_wakes.finish(database, bound.connection_id, product, generation, now)


def _receive(
    reach: Reach, route: str, bound: linear_events.Binding, issue: dict[str, Any], generation: int
) -> None:
    changed = datetime.fromisoformat(str(issue["updatedAt"]).replace("Z", "+00:00")).timestamp()
    if linear_read_versions.seen(reach, route, bound, issue):
        return
    event = LinearIssueEvent.model_validate(
        {
            "type": "Issue",
            "action": "update",
            "organizationId": reach.connection.workspace.id if reach.connection.workspace else "",
            "webhookTimestamp": int(changed * 1000),
            "data": {
                "id": issue["id"],
                "teamId": issue["team"]["id"],
                "projectId": _id(issue.get("project")),
                "assigneeId": _id(issue.get("assignee")),
                "creatorId": _id(issue.get("creator")),
                "subscriberIds": [
                    member["id"]
                    for member in cast(
                        list[dict[str, Any]],
                        cast(dict[str, Any], issue.get("subscribers") or {}).get("nodes", []),
                    )
                ],
            },
        }
    )
    payload = json.dumps(
        {
            **event.model_dump(mode="json"),
            "atlas_startup": {
                "generation": generation,
                "binding_revision": bound.revision,
                "grants": observations.grants_of(reach.connection),
            },
        }
    )
    receipts.receive(
        reach.using.database,
        route,
        bound.connection_id,
        bound.routine_id,
        bound.revision,
        "startup:"
        + str(generation)
        + ":"
        + str(bound.revision)
        + ":"
        + str(issue["id"])
        + ":"
        + str(issue["updatedAt"]),
        hashlib.sha256(payload.encode()).hexdigest(),
        payload,
        reach.now(),
    )


def _iso(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).isoformat()


def _id(value: object) -> str | None:
    return cast(dict[str, Any], value).get("id") if isinstance(value, dict) else None
