"""Refresh a ready meeting's or a promise's evidence before direct Atlas investigation: a promise
is read off its Rolodex page and source note as they stand now (`store.promise_observations`)."""

import sqlite3

from atlas.api import source_authority
from atlas.connections.reach import Using
from atlas.store import observations, promise_observations


def allowed(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """Whether every account the promise's evidence came from still reads it as it did."""
    return all(
        source_authority.current(database, grant["connection_id"], grant["grants"])
        for grant in observations.admission_of(observation).source_grants
    )


async def refresh(using: Using, observation: observations.Observation) -> dict[str, object] | None:
    if not allowed(using.database, observation):
        return None
    if observation.source == "atlas.meeting":
        return promise_observations.meeting_context(
            using.database, observation.resource, observation.version
        )
    return promise_observations.current_context(observation)
