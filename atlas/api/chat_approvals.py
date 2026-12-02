"""How long a chat's approval card waits, Grok Bot's way (PR #166,
`cards/CARD-STATES-AND-RELIABILITY.md` 2.2): as long as the user's own turn does; 30 minutes when
it was raised with nobody waiting (a turn Atlas started itself), 10 for a command on the user's
Mac or a card asking to use an app there (Grok Bot's local permission asks); and the user's next
message in
that chat cancels it. An Atlas card on Approvals waits until the user presses one of its keys.
Both are kept as why the card was dismissed (`store.card_expiries` with its wait,
`store.card_cancellations`), apart from the words that tell the model."""

import sqlite3

from atlas.api.approval_cards import ApprovalDesk
from atlas.api.expired_cards import expired_problem, on_the_mac, tool_of
from atlas.card_kinds import in_family
from atlas.store import (
    action_reviews,
    review_visibility,
    sessions,
    tasks,
)
from atlas.store.approvals import Card, waiting_in
from atlas.store.card_outcomes import Cancelled, Expired
from atlas.store.mac_app_grants import MAC_APP_CARD

# How long a card raised with nobody waiting waits; one about the user's Mac, always.
EXPIRES_AFTER = 30 * 60
ON_THE_MAC_EXPIRES_AFTER = 10 * 60

INTERRUPTED = (
    "Error: {tool} did not run: its approval card was interrupted by the user's new message before"
    " anyone answered it."
)


def _waiting_in_chats(database: sqlite3.Connection, session_id: str | None) -> list[Card]:
    """The held-action cards waiting for the user, in `session_id` (or any chat); never one an
    Auto Review card holds, which goes with it, nor one a page's ask box raised, which lives on
    Approvals."""
    waiting = waiting_in(database, in_family("held_action"), session_id=session_id)
    chats = sessions.in_chats(database, sorted({card.session_id for card in waiting}))
    return [
        card
        for card in waiting
        if card.session_id in chats and not review_visibility.internal(database, card.id)
    ]


def waiting_in_chat(database: sqlite3.Connection, session_id: str) -> list[Card]:
    """The held-action cards waiting for the user in the chat `session_id`, as
    `cancel_waiting` would cancel them."""
    return _waiting_in_chats(database, session_id)


def cancel_waiting(desk: ApprovalDesk, database: sqlite3.Connection, session_id: str) -> None:
    """The user wrote again in `session_id`: its waiting approval cards are cancelled, each saying
    so to the model with that message, and kept as cancelled (`store.card_cancellations`)."""
    for card in _waiting_in_chats(database, session_id):
        desk.dismiss(
            card.id, by=None, problem=INTERRUPTED.format(tool=tool_of(card)), ending=Cancelled()
        )


def expire(desk: ApprovalDesk, database: sqlite3.Connection, *, now: float) -> None:
    """Every approval card raised with nobody waiting that has waited `EXPIRES_AFTER`: expired,
    final for its action, and kept as expired with how long it waited (`store.card_expiries`)."""
    for card in _waiting_in_chats(database, None):
        if _out_of_time(database, card, now):
            desk.dismiss(
                card.id, by=None, problem=expired_problem(card), ending=Expired(_waits(card))
            )


def _about_the_mac(card: Card) -> bool:
    return card.kind == MAC_APP_CARD or on_the_mac(card)


def _waits(card: Card) -> float:
    """How long `card` waits before it expires, in seconds."""
    return ON_THE_MAC_EXPIRES_AFTER if _about_the_mac(card) else EXPIRES_AFTER


def _out_of_time(database: sqlite3.Connection, card: Card, now: float) -> bool:
    if now - card.created_at < _waits(card):
        return False
    return _about_the_mac(card) or _nobody_waiting(database, card)


def _nobody_waiting(database: sqlite3.Connection, card: Card) -> bool:
    """Whether the card's turn is one Atlas started itself, with nobody waiting."""
    task = action_reviews.task_for(database, card.id)
    return task is not None and sessions.started_by_atlas(
        database, tasks.root(database, task).message_id
    )
