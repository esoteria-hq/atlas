"""New-email duplicates stay one draft; a later user turn may propose its replacement."""

import re
import sqlite3
from typing import cast

from atlas.authority import AuthorityChanged
from atlas.store import action_reviews, approvals, tasks
from atlas.store.approvals import Card, JsonObject


def same_email(left: Card, connection_id: str | None, payload: JsonObject) -> bool:
    """Same account, recipients and topic, before either email has a conversation thread."""

    def people(value: object) -> set[str]:
        return (
            {str(each).lower() for each in cast(list[object], value)}
            if isinstance(value, list)
            else set()
        )

    def forwarded_id(raw: JsonObject) -> str | None:
        fwd = raw.get("forwarding")
        if not isinstance(fwd, dict):
            return None
        message_id = cast(JsonObject, fwd).get("message_id")
        return str(message_id) if message_id else None

    return (
        left.kind == "email.send"
        and left.connection_id == connection_id
        and not left.payload.get("thread_id")
        and not payload.get("thread_id")
        and forwarded_id(left.payload) == forwarded_id(payload)
        and people(left.payload.get("to")) == people(payload.get("to"))
        and topic(str(left.payload.get("subject") or ""))
        == topic(str(payload.get("subject") or ""))
    )


def topic(subject: str) -> str:
    words = subject.strip()
    while (prefix := re.match(r"(?i)(re|fwd?|aw|sv)\s*:\s*", words)) is not None:
        words = words[prefix.end() :]
    return " ".join(words.casefold().split())


def replaces(
    database: sqlite3.Connection,
    previous: Card,
    *,
    session: str,
    task: tasks.Task | None,
    payload: JsonObject,
) -> bool:
    """A changed draft from a fresh user turn in this chat may replace its earlier proposal.
    Repeated background work, other chats and unchanged retries still deduplicate."""
    if task is None or previous.session_id != session or previous.payload == payload:
        return False
    root = tasks.root(database, task)
    if not action_reviews.answers_in_chat(root):
        return False
    earlier = action_reviews.task_for(database, previous.id)
    if earlier is None:
        return False
    if tasks.root(database, earlier).id != root.id:
        return True
    try:
        action_reviews.check(database, previous.id)
    except AuthorityChanged:
        return True
    return action_reviews.directed_since(database, previous.id)


def replaced_by(database: sqlite3.Connection, card: Card, task: tasks.Task | None) -> list[Card]:
    return [
        other
        for other in approvals.waiting_cards(database)
        if other.id != card.id
        and same_email(other, card.connection_id, card.payload)
        and replaces(database, other, session=card.session_id, task=task, payload=card.payload)
    ]
