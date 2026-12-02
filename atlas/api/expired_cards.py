"""A chat's approval card nobody answered in time (`chat_approvals.expire`): what it tells the
model, and Grok Bot's Always allow next time on an expired Auto Review card that came with a rule,
which saves that rule to Allow automatically, runs nothing and wakes nobody
(`docs/adr/2026-10-30-chat-cards-follow-grok-bots-card-workflow.md`, amended 2026-11-02). A card
counts as expired as `store.card_expiries` kept it, never by its words."""

import sqlite3
from typing import Literal, cast

from atlas.api import auto_review_cards, draft_mode, held_actions
from atlas.approvals import approvals
from atlas.store import action_permissions, auto_review_rules, card_expiries, sessions
from atlas.store.approvals import Card
from atlas.store.mac_app_grants import MAC_APP_CARD
from atlas.tool_names import current_arguments, current_name
from atlas.tools.auto_review_calls import AUTO_REVIEW_CARD
from atlas.tools.tool_effects import on_users_computer

EXPIRED = "Error: {tool} did not run: its approval card expired before anyone answered it."
UNANSWERED_ON_THE_MAC = (
    "The request to run this on the user's computer went unanswered, so nothing ran."
)
UNANSWERED_APP = "The request to use {app} on the user's Mac went unanswered, so nothing ran."
NOT_OFFERED = "Only a chat card that expired with a rule to save can save it for next time."

type NextTime = Literal["offered", "saved"]


def expired_problem(card: Card) -> str:
    """What `card` tells the model once nobody answered it in time."""
    if on_the_mac(card):
        return UNANSWERED_ON_THE_MAC
    if card.kind == MAC_APP_CARD:
        return UNANSWERED_APP.format(app=card.payload["app"])
    return EXPIRED.format(tool=tool_of(card))


def on_the_mac(card: Card) -> bool:
    """Whether the card holds a command on the user's Mac."""
    tool, arguments = card.payload.get("tool"), card.payload.get("arguments")
    if not isinstance(tool, str):
        return False
    name = current_name(tool)
    if name == "RunMacCommand":
        return True
    return (
        name == "Shell"
        and isinstance(arguments, dict)
        and on_users_computer(name, current_arguments(tool, cast(dict[str, object], arguments)))
    )


def tool_of(card: Card) -> str:
    """The call the card held, as the model knows it."""
    return str(card.payload.get("tool") or action_permissions.action_of(card) or card.kind)


def allow_next_time(database: sqlite3.Connection, card: Card) -> NextTime | None:
    """Whether `card` offers Always allow next time ("offered"), has saved its rule ("saved", the
    rule now in Allow automatically), or neither (None): only a chat's Auto Review card that
    expired with a rule its Always allow could have saved."""
    expired = (
        card.kind == AUTO_REVIEW_CARD
        and card.status == "dismissed"
        and card_expiries.expired(database, card.id)
    )
    if not expired or not sessions.in_chats(database, [card.session_id]):
        return None
    if not held_actions.offers_always(card, draft_mode.paused_by_rule(database, card)):
        return None
    return "saved" if auto_review_rules.allows(database, str(card.payload["rule"])) else "offered"


def save_for_next_time(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    """Save the expired `card`'s rule to Allow automatically, as its Always allow would have;
    saving it again adds nothing. Raises approvals.CardRefused, changing nothing, for a card that
    doesn't offer it or whose rule finds Allow automatically full."""
    if allow_next_time(database, card) is None:
        raise approvals.CardRefused(NOT_OFFERED)
    auto_review_cards.check_rule_to_save(database, card)
    auto_review_cards.save_rule(database, card, now=now)
