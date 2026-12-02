"""Durable minimal Linear versions actually read under an eligible task and current source scope."""

import json
from typing import Any

from atlas.connections.reach import Reach
from atlas.integrations.linear_events import Binding
from atlas.store import observations, source_positions, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS


def _key(route: str, resource: str) -> str:
    return "linear-read-version:" + route + ":" + resource


def seen(reach: Reach, route: str, bound: Binding, issue: dict[str, Any]) -> bool:
    position = source_positions.find(
        reach.using.database, bound.connection_id, _key(route, str(issue["id"]))
    )
    if position is None or not position.marker:
        return False
    marker: dict[str, Any] = json.loads(position.marker)
    if (marker.get("updated_at"), marker.get("revision"), marker.get("grants")) != (
        issue.get("updatedAt"),
        bound.revision,
        observations.grants_of(reach.connection),
    ):
        return False
    row = reach.using.database.execute(
        "SELECT status FROM tasks WHERE id=?", (marker.get("task_id"),)
    ).fetchone()
    return row is not None and row[0] in TASKS.group("not_given_up")


def remember(
    reach: Reach,
    observation: observations.Observation,
    task: tasks.Task,
    bound: Binding,
    issue: dict[str, Any],
) -> None:
    """Persist no issue body, only a provider version read after all current authority checks."""
    version = issue.get("updatedAt")
    if not isinstance(version, str) or not version:
        return
    route = observations.admission_of(observation).route
    if route is None:
        row = reach.using.database.execute(
            "SELECT route FROM linear_event_receipts WHERE id=? AND connection_id=?",
            (observation.version, bound.connection_id),
        ).fetchone()
        route = row[0] if row else None
    if route is None:
        return
    with transaction(reach.using.database):
        source_positions.save(
            reach.using.database,
            bound.connection_id,
            _key(route, observation.resource),
            json.dumps(
                {
                    "updated_at": version,
                    "revision": bound.revision,
                    "grants": observations.grants_of(reach.connection),
                    "task_id": task.id,
                }
            ),
            None,
            reach.now(),
            again_at=source_positions.UNTIL_WOKEN,
        )
