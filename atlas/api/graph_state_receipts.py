"""One current Graph state is investigated once across push reordering and incremental recovery."""

import json

from atlas.api.graph_observers import fingerprint
from atlas.connections.reach import Using
from atlas.store import observations, source_positions, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS


def duplicate(
    using: Using,
    task: tasks.Task,
    observation: observations.Observation,
    context: dict[str, object],
) -> bool:
    """Whether another live task already handles this same state, so this one has nothing new;
    otherwise this task is recorded as handling it. The owning Task can refresh again after
    questions; failed/stopped work remains retryable."""
    admission = observations.admission_of(observation)
    key = (
        "graph:handled:"
        + str(admission.route)
        + ":"
        + str(admission.binding_revision)
        + ":"
        + observation.resource
    )
    previous = source_positions.find(using.database, observation.connection_id, key)
    digest = fingerprint(context)
    marker: dict[str, str] = json.loads(previous.marker) if previous and previous.marker else {}
    other = tasks.find(using.database, marker.get("task_id", ""))
    if (
        marker.get("digest") == digest
        and other
        and other.id != task.id
        and other.status not in TASKS.group("not_done")
    ):
        return True
    with transaction(using.database):
        source_positions.save(
            using.database,
            observation.connection_id,
            key,
            json.dumps({"digest": digest, "task_id": task.id}),
            None,
            using.clock().timestamp(),
            again_at=source_positions.UNTIL_WOKEN,
        )
    return False
