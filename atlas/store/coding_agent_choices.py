"""The user's word on their coding agents (Pi, configured ACP harnesses, or Claude Code / Codex),
told to Atlas in a chat or Settings: where each runs and which coding agent does a job that names
none."""

import sqlite3
from dataclasses import dataclass, field
from typing import cast

from atlas.coding_agent_kinds import ATLAS, CodingAgentName, Place
from atlas.store.db import transaction


@dataclass(frozen=True)
class Choices:
    default: CodingAgentName = ATLAS
    places: dict[str, Place] = field(default_factory=dict[str, Place])

    def place(self, agent: str) -> Place | None:
        return self.places.get(agent)


def read(database: sqlite3.Connection) -> Choices:
    rows = database.execute(
        "SELECT agent, place, is_default FROM coding_agent_choices ORDER BY agent"
    ).fetchall()
    default = cast(CodingAgentName, next((agent for agent, _, chosen in rows if chosen), ATLAS))
    places: dict[str, Place] = {
        str(agent): cast(Place, place) for agent, place, _ in rows if place is not None
    }
    return Choices(default, places)


def make_default(database: sqlite3.Connection, agent: CodingAgentName, *, now: float) -> None:
    """`agent` does every job that names no coding agent from now on; Atlas's coding agent
    (`ATLAS`) takes it back."""
    with transaction(database):
        database.execute("UPDATE coding_agent_choices SET is_default = 0, chosen_at = ?", (now,))
        if agent != ATLAS:
            database.execute(
                "INSERT INTO coding_agent_choices(agent, is_default, chosen_at) VALUES(?, 1, ?)"
                " ON CONFLICT(agent) DO UPDATE SET is_default = 1, chosen_at = excluded.chosen_at",
                (agent, now),
            )


def remember_place(database: sqlite3.Connection, agent: str, place: Place, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO coding_agent_choices(agent, place, chosen_at) VALUES(?, ?, ?)"
            " ON CONFLICT(agent) DO UPDATE SET place = excluded.place,"
            " chosen_at = excluded.chosen_at",
            (agent, place, now),
        )


def forget(database: sqlite3.Connection, agent: str) -> None:
    """Drop stored default and place preferences for a removed custom harness."""
    with transaction(database):
        database.execute("DELETE FROM coding_agent_choices WHERE agent = ?", (agent,))
