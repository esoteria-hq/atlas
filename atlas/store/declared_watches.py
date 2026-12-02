"""Durable exact-resource selections retain verified origin evidence and current revision fences."""

import json
import sqlite3
import uuid
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class Watch:
    connection_id: str
    capability: str
    resource: str
    revision: str
    grants: str
    owner_task_id: str | None
    owner_call_id: str | None
    proof_json: str


def listed(database: sqlite3.Connection, connection_id: str) -> list[Watch]:
    return [
        Watch(*row)
        for row in database.execute(
            "SELECT * FROM declared_resource_watches WHERE connection_id=? "
            "ORDER BY capability,resource",
            (connection_id,),
        )
    ]


def find(
    database: sqlite3.Connection, connection_id: str, capability: str, resource: str
) -> Watch | None:
    return next(
        (
            watch
            for watch in listed(database, connection_id)
            if watch.capability == capability and watch.resource == resource
        ),
        None,
    )


def save(
    database: sqlite3.Connection,
    connection_id: str,
    capability: str,
    resource: str,
    grants: str,
    *,
    enabled: bool,
    owner_task_id: str | None,
    owner_call_id: str | None,
    proof: dict[str, object],
) -> None:
    with transaction(database):
        if not enabled:
            database.execute(
                "DELETE FROM declared_resource_watches WHERE connection_id=? "
                "AND capability=? AND resource=?",
                (connection_id, capability, resource),
            )
            database.execute(
                "DELETE FROM source_positions WHERE connection_id=? AND product=?",
                (connection_id, "declared:" + capability + ":" + resource),
            )
            return
        previous = find(database, connection_id, capability, resource)
        if not previous and len(listed(database, connection_id)) >= 100:
            raise ValueError("Select at most 100 exact declared resources for this connection.")
        revision = uuid.uuid4().hex
        if (
            previous
            and previous.grants == grants
            and previous.owner_task_id == owner_task_id
            and previous.owner_call_id == owner_call_id
            and previous.proof_json == json.dumps(proof)
        ):
            revision = previous.revision
        database.execute(
            "INSERT INTO declared_resource_watches VALUES(?,?,?,?,?,?,?,?) "
            "ON CONFLICT(connection_id,capability,resource) DO UPDATE SET "
            "revision=excluded.revision,grants=excluded.grants,"
            "owner_task_id=excluded.owner_task_id,owner_call_id=excluded.owner_call_id,"
            "proof_json=excluded.proof_json",
            (
                connection_id,
                capability,
                resource,
                revision,
                grants,
                owner_task_id,
                owner_call_id,
                json.dumps(proof),
            ),
        )
