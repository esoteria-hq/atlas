"""Connector custom instructions: the user's standing note for each connector, how they want its
tools used ("In HubSpot, always set me as the deal owner"), saved by `SetConnectorInstructions`
and said in the chat prompt's Connector custom instructions. A connector is a connected app, by
its provider id (hubspot), or one custom connector, by its connection id, the namespace the tool
catalog names it by."""

import sqlite3
from dataclasses import dataclass

from atlas.store.connections import list_connections
from atlas.store.db import transaction


@dataclass(frozen=True)
class Connector:
    id: str
    # The name the user knows it by (HubSpot, or the name they gave a custom connector).
    name: str
    # Whether any of its accounts is connected now.
    connected: bool


def connectors(database: sqlite3.Connection) -> list[Connector]:
    """Each connector the user has an account with, in the order they first connected it."""
    found: dict[str, Connector] = {}
    for connection in list_connections(database):
        id = connection.id if connection.custom else connection.provider
        name = connection.app_name
        connected = connection.state == "connected" or (id in found and found[id].connected)
        found[id] = Connector(id, name, connected)
    return list(found.values())


def save(database: sqlite3.Connection, connector: str, instructions: str, *, now: float) -> None:
    """Keep `instructions` as the connector's note, in place of any it had; empty clears it."""
    with transaction(database):
        if instructions:
            database.execute(
                "INSERT INTO connector_instructions (connector, instructions, saved_at)"
                " VALUES (?, ?, ?) ON CONFLICT (connector) DO UPDATE SET"
                " instructions = excluded.instructions, saved_at = excluded.saved_at",
                (connector, instructions, now),
            )
        else:
            database.execute("DELETE FROM connector_instructions WHERE connector = ?", (connector,))


def saved(database: sqlite3.Connection) -> dict[str, str]:
    """Every connector's note, by connector id."""
    rows = database.execute("SELECT connector, instructions FROM connector_instructions")
    return {connector: instructions for connector, instructions in rows}


def prompt_lines(database: sqlite3.Connection) -> list[str]:
    """One `- name: note` line per connected connector with a note, as Grok Bot's Connector
    custom instructions list them, the note's line breaks made spaces; a connector no longer
    connected says nothing."""
    notes = saved(database)
    return [
        f"- {connector.name}: {' '.join(notes[connector.id].split())}"
        for connector in connectors(database)
        if connector.connected and connector.id in notes
    ]
