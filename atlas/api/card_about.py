"""An Atlas card's about line (`CardAbout`): the rep's routine its work ran for and the app item
the observation that started it was about. The work's result card and each approval card it
prepared say it alike, each its own."""

import json
import sqlite3
from typing import cast

from atlas.api.contracts.approvals import AppItem, CardAbout
from atlas.store import app_items, connections, execution_cards, observations, routines


def about(database: sqlite3.Connection, card: execution_cards.Card) -> CardAbout:
    """The rep's routine the card's work ran for, by its name as it is now (as it was, once the
    routine is gone; Atlas's own checks and the briefs are no routine of the rep's), and the app
    item the observation that started it was about."""
    found = app_items.of_card(database, card.task_id)
    item = (
        AppItem(
            app=found.app,
            title=found.title,
            state=found.state,
            people=list(found.people),
            link=found.link,
            ref=found.ref,
        )
        if found
        else _meeting(database, card) or _connection(database, card)
    )
    if card.origin_kind != "routine" or not card.routine_id:
        return CardAbout(item=item)
    routine = routines.find(database, card.routine_id)
    name = routine.name if routine else json.loads(card.definition_json).get("name")
    return CardAbout(routine=name if isinstance(name, str) and name else None, item=item)


def _connection(database: sqlite3.Connection, card: execution_cards.Card) -> AppItem | None:
    """The app a connection's card is about, by its name ("Slack"; a custom connection by its own,
    "Company CRM"); None for any other card. Live 2026-10-22 such a card read "About a
    connection"."""
    if card.origin_kind != "connection" or not card.origin_id:
        return None
    account = connections.find_connection(database, card.origin_id)
    if account is None or account.provider not in connections.PROVIDER_NAMES:
        return None
    name = account.app_name
    return AppItem(app=name, title=name, state=None, people=[], link=None)


def _meeting(database: sqlite3.Connection, card: execution_cards.Card) -> AppItem | None:
    """The meeting whose change started the card's work (its write-up ready, say), as the rep
    knows it on the Calendar; None for work no meeting started. Live 2026-10-20 such a card read
    "From something in your apps"."""
    if card.origin_kind != "event" or not card.origin_id:
        return None
    observation = observations.find(database, card.origin_id)
    if observation is None or observation.source != "atlas.meeting":
        return None
    meeting = observation.context.get("meeting")
    title = cast(dict[str, object], meeting).get("title") if isinstance(meeting, dict) else None
    if not isinstance(title, str) or not title.strip():
        return None
    return AppItem(app="Calendar", title=title.strip(), state=None, people=[], link=None)
