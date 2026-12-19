"""GitHub observation authority checks for admitted GitHub webhook and polling events."""

import sqlite3

from atlas.api import source_authority
from atlas.store import observations


def current(database: sqlite3.Connection, observation: observations.Observation) -> bool:
    """Whether the GitHub connection and grants that admitted `observation` are still current."""
    return source_authority.admitted(database, observation)
