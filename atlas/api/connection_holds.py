"""The work a connection holds, with plain action phrases for reconnect need words: the cards off a
chat waiting on it (`returned_cards.held_by`, a returned card among them), its failed cards and
its unique held runs."""

import sqlite3
from collections import defaultdict

from atlas.api.card_connections import connection_of
from atlas.api.card_views import action_headings
from atlas.store import (
    approval_attention,
    approvals,
    connections,
    failed_cards,
    lost_access,
    returned_cards,
    review_visibility,
    sessions,
)
from atlas.store.approvals import Card

_PHRASED = frozenset(
    {
        "email.send",
        "slack.send",
        "imessage.send",
        "calendar.change",
        "crm.change",
        "notes.append",
    }
)


def holds_by_connection(database: sqlite3.Connection) -> dict[str, tuple[str | None, ...]]:
    """Count held cards Needs you shows, failed minus dismissed cards and unique held runs."""
    connected = connections.list_connections(database)
    cards = [*_held_off_chats(database), *failed_cards.waiting(database)]
    headings = action_headings([card for card in cards if card.kind in _PHRASED])
    held: dict[str, list[str | None]] = defaultdict(list)
    for card in cards:
        if account := connection_of(card, connected):
            held[account.id].append(headings.get(card.id))
    for connection_id, runs in lost_access.held_by_connection(database).items():
        held[connection_id].extend(None for _ in runs)
    return {connection_id: tuple(items) for connection_id, items in held.items()}


def _held_off_chats(database: sqlite3.Connection) -> list[Card]:
    """Waiting cards their lost connection holds, as Needs you shows them: off a chat, not kept
    from the user's view, not set aside with Not now."""
    held = [
        card
        for card in approvals.waiting_cards(database)
        if returned_cards.held_by(database, card) is not None
    ]
    chats = sessions.in_chats(database, sorted({card.session_id for card in held}))
    hidden = review_visibility.hidden_cards(database, [card.id for card in held])
    aside = approval_attention.until(database, [card.id for card in held])
    return [
        card
        for card in held
        if card.session_id not in chats and card.id not in hidden and card.id not in aside
    ]
