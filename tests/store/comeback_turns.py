"""A chat whose turn opened an Open item, and the Comeback its due Next check starts there, as the
engine stores them: what the store's tests of Comebacks share."""

import json
import sqlite3
import uuid

from atlas.store import (
    action_reviews,
    approvals,
    next_check_authority,
    next_checks,
    observations,
    open_items,
    sessions,
    tasks,
)
from tests.store.work_origins import NOW, asked

DUE = NOW + 3600
GOAL = {
    "goal_key": "harbour-hotel",
    "text": "The user is choosing between two hotels for the Lisbon trip.",
    "done_when": "A hotel is booked or the user drops it.",
    "next": "Ask which hotel to book.",
    "waiting_on": "user",
    "check_at": DUE,
}


def chats_item(
    database: sqlite3.Connection, goal: str = "harbour-hotel"
) -> tuple[tasks.Task, open_items.Item]:
    """A finished turn of the user's chat that wrote the item for `goal` first; the turn and the
    item."""
    chat = asked(database, "Find me a hotel in Lisbon")
    values = {**GOAL, "goal_key": goal}
    added = open_items.add(database, values, evidence="Asked.", task_id=chat.id, now=NOW)
    next_check_authority.keep(database, added.id, chat, limits=[], ends_at=None)
    assert tasks.finish(database, chat, "completed", now=NOW)
    return chat, item_now(database, added.id)


def came_back(
    database: sqlite3.Connection, chat: tasks.Task, item_id: str, now: float
) -> tasks.Task:
    """The Comeback the item's due Next check started at `now`: its row admitted to a hidden turn
    of Atlas's own in the chat, running."""
    item = item_now(database, item_id)
    told = f"[Atlas note, not from the user] Nobody wrote. Open item {item_id} came due."
    shown = sessions.DisplayMetadata(from_atlas=True, hidden=True)
    message = sessions.add_message(
        database, chat.session_id, sessions.Message("user", told, display_metadata=shown), now=now
    )
    turn = tasks.begin(
        database,
        session_id=chat.session_id,
        message_id=message,
        instruction=told,
        trigger="chat",
        toolset="chat",
        owner="engine",
        now=now,
    )
    receipt = observations.receive(database, next_checks.observation(item, now), now)
    assert observations.admit(database, receipt.id, turn.id)
    return turn


def item_now(database: sqlite3.Connection, item_id: str) -> open_items.Item:
    found = open_items.get(database, item_id)
    assert found is not None
    return found


def drafted(database: sqlite3.Connection, turn: tasks.Task) -> approvals.Card:
    """A draft the turn proposed, still waiting for the user's yes."""
    card = approvals.create_card(
        database,
        session_id=turn.session_id,
        tool_call_id="call-" + uuid.uuid4().hex,
        connection_id=None,
        account="user@acme.com",
        kind="email.send",
        payload={"to": ["front-desk@harbour.pt"], "subject": "Rooms", "body": "Two rooms?"},
        summary="Email to front-desk@harbour.pt: Rooms",
        now=NOW,
    )
    action_reviews.bind(database, card.id, turn)
    return card


def sends(database: sqlite3.Connection, turn: tasks.Task, words: str, now: float = DUE) -> None:
    """The turn's SendToUser that worked, stored as its run stores it."""
    call = sessions.ToolCall("call-" + turn.id, "SendToUser", json.dumps({"content": words}))
    sessions.add_message(
        database,
        turn.session_id,
        sessions.Message("assistant", "", tool_calls=(call,)),
        now=now,
        task_id=turn.id,
    )
    sessions.add_message(
        database,
        turn.session_id,
        sessions.Message(
            "tool", json.dumps({"sent": True}), tool_call_id=call.call_id, tool_name="SendToUser"
        ),
        now=now,
        task_id=turn.id,
    )
