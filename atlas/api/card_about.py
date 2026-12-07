"""An Atlas card's about line (`CardAbout`): the user's routine its work ran for and the app item
the observation that started it was about."""

import json
import sqlite3
from typing import cast

from atlas.api.contracts.approval_actions import AppItem
from atlas.api.contracts.approvals import CardAbout
from atlas.store import app_items, connections, execution_cards, observations, routines


def about(database: sqlite3.Connection, card: execution_cards.Card) -> CardAbout:
    """The user's routine the card's work ran for, by its name as it is now (as it was, once the
    routine is gone; Atlas's own checks and the briefs are no routine of the user's), and the app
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
    if card.origin_kind != "connection" or not card.origin_id:
        return None
    account = connections.find_connection(database, card.origin_id)
    if account is None or account.provider not in connections.PROVIDER_NAMES:
        return None
    name = account.app_name
    return AppItem(app=name, title=name, state=None, people=[], link=None)


def _meeting(database: sqlite3.Connection, card: execution_cards.Card) -> AppItem | None:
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
