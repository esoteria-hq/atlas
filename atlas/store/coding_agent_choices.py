"""The user's word on their own coding agents (Claude Code, Codex), told to Atlas in a chat: where
each runs (the cloud computer, or their Mac, asked the first time a job names it and changed when
they say so) and which coding agent does a job that names none ("always use my Claude Code", until
they say otherwise). Nothing said: Atlas's coding agent, and the place still to be asked. There is
no settings page for it (.scratch/coding-agents/spec.md, Out of Scope); only `CodingAgent`
writes here, on the user's word."""

import sqlite3
from dataclasses import dataclass, field
from typing import cast

from atlas.coding_agent_kinds import ATLAS, CodingAgentName, Place, UsersAgent
from atlas.store.db import transaction


@dataclass(frozen=True)
class Choices:
    """The coding agent a job that names none goes to, and where each of the user's own runs."""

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


def remember_place(
    database: sqlite3.Connection, agent: UsersAgent, place: Place, *, now: float
) -> None:
    """The user's `agent` runs on `place` until they say otherwise."""
    with transaction(database):
        database.execute(
            "INSERT INTO coding_agent_choices(agent, place, chosen_at) VALUES(?, ?, ?)"
            " ON CONFLICT(agent) DO UPDATE SET place = excluded.place,"
            " chosen_at = excluded.chosen_at",
            (agent, place, now),
        )
