"""The app item an Atlas card is about (GLOSSARY: App item): its app, title, state, people and a
link that opens it there, built by the engine from what the app sent, never from the model
(`.scratch/card-system/spec.md` decisions 3 and 6). Each app with events describes how its items
look (`app_item_descriptions`); any other app shows its app, title and link. The item is built when
the observation arrives, while its whole context is there (a day later only references remain)."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

from atlas.store.app_item_descriptions import DESCRIPTIONS as DESCRIPTIONS
from atlas.store.app_item_descriptions import AppItem as AppItem
from atlas.store.app_item_descriptions import fallback
from atlas.store.connections import PROVIDER_NAMES, Connection, find_connection

if TYPE_CHECKING:
    from atlas.store.observations import Observation

# Sources that are Atlas's own work or a whole connection, about no item in an app; a Wake-up the
# round started names what it read in the model's words, never what an app sent.
NO_ITEM = frozenset(
    {
        "atlas.check",
        "atlas.commitment",
        "atlas.meeting",
        "atlas.round",
        "connection.ready",
        "device.ready",
    }
)

_BY_SOURCE = {
    "google.calendar": "google_calendar",
    "graph.calendar": "outlook_calendar",
    "graph.mail": "outlook",
    "google.drive": "google_drive",
    "graph.drive": "onedrive",
    "google.chat": "google_chat",
    "google.meet": "google_meet",
    "graph.teams": "teams",
    "graph.transcripts": "teams",
    "slack.thread": "slack",
    "linear.issue": "linear",
    "device.imessage": "imessage",
    "device.note": "apple_notes",
    "device.obsidian": "obsidian",
    "device.file": "mac_files",
    "custom.webhook": "webhook",
}
# Names of the apps that are a product of a provider, not a provider of their own.
NAMES = {
    "gmail": "Gmail",
    "outlook": "Outlook",
    "google_calendar": "Google Calendar",
    "outlook_calendar": "Outlook Calendar",
    "google_drive": "Google Drive",
    "onedrive": "OneDrive",
    "google_chat": "Google Chat",
    "google_meet": "Google Meet",
    "teams": "Microsoft Teams",
    "imessage": "Messages",
    "apple_notes": "Notes",
    "obsidian": "Obsidian",
    "mac_files": "Files",
    "webhook": "Webhook",
}


@dataclass(frozen=True)
class Where:
    """The account the item is in, as its link needs it: the provider and the mailbox, Slack
    workspace address, or CRM account (HubSpot's hub id, Salesforce's or Pipedrive's address)."""

    provider: str | None
    address: str | None


def app_of(observation: Observation, provider: str | None) -> str | None:
    """Which app the observation is from, by its id in `DESCRIPTIONS` or `NAMES` or a provider
    id; None for one about no item (`NO_ITEM`)."""
    if observation.source in NO_ITEM:
        return None
    if observation.source in _BY_SOURCE:
        return _BY_SOURCE[observation.source]
    if observation.source == "mail.changed":
        return "outlook" if provider == "microsoft" else "gmail"
    head = observation.resource.split(":", 1)[0]
    if observation.source == "business.changed" and head in {"github", "notion", "figma"}:
        return head
    named = observation.context.get("provider")
    if isinstance(named, str) and named:
        return named
    if observation.source == "declared.changed":
        return head.split(".", 1)[0] or provider
    return provider


def describe(observation: Observation, provider: str | None, address: str | None) -> AppItem | None:
    """The item as its app describes it, else its app, title and link; None when the observation
    is about no item or names nothing to call it."""
    app = app_of(observation, provider)
    if app is None:
        return None
    name = NAMES.get(app) or PROVIDER_NAMES.get(app, app)
    described = DESCRIPTIONS.get(app)
    try:
        item = described(name, observation, address) if described else None
        return item or fallback(name, observation)
    except (AttributeError, KeyError, TypeError, ValueError, IndexError):
        # What an app sends is its own shape, which may not be the one its description knows.
        return None


def keep(database: sqlite3.Connection, observation_id: str, observation: Observation) -> None:
    """Build and keep the item the new observation is about; nothing when it is about none."""
    connection = find_connection(database, observation.connection_id)
    where = _where(connection)
    item = describe(observation, where.provider, where.address)
    if item is None:
        return
    database.execute(
        "INSERT OR REPLACE INTO app_items(observation_id,app,title,state,people_json,link,ref)"
        " VALUES(?,?,?,?,?,?,?)",
        (
            observation_id,
            item.app,
            item.title,
            item.state,
            json.dumps(item.people),
            item.link,
            item.ref,
        ),
    )


def find(database: sqlite3.Connection, observation_id: str) -> AppItem | None:
    row = database.execute(
        "SELECT app,title,state,people_json,link,ref FROM app_items WHERE observation_id=?",
        (observation_id,),
    ).fetchone()
    if row is None:
        return None
    return AppItem(row[0], row[1], row[2], tuple(json.loads(row[3])), row[4], row[5])


def of_card(database: sqlite3.Connection, task_id: str) -> AppItem | None:
    """The item the work behind an Atlas card is about: the observation that started it, Atlas's
    own (the card's origin) or a routine run's (its occurrence)."""
    row = database.execute(
        "SELECT i.observation_id FROM app_items i WHERE i.observation_id IN ("
        "SELECT origin_id FROM execution_cards WHERE task_id=? AND origin_kind IN "
        "('event','connection') UNION ALL SELECT substr(occurrence,13) FROM routine_runs "
        "WHERE task_id=? AND occurrence LIKE 'observation:%') LIMIT 1",
        (task_id, task_id),
    ).fetchone()
    return find(database, row[0]) if row else None


def _where(connection: Connection | None) -> Where:
    if connection is None:
        return Where(None, None)
    if connection.provider == "slack":
        return Where("slack", connection.workspace_address or None)
    if connection.crm and connection.provider == "hubspot":
        return Where("hubspot", connection.crm.id)
    if connection.crm and connection.provider in {"salesforce", "pipedrive"}:
        return Where(connection.provider, connection.crm.address or None)
    return Where(connection.provider, connection.address or None)
