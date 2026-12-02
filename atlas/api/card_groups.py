"""Card groups (GLOSSARY: Card group; docs/adr/2026-11-09-one-card-for-many-approvals.md): the
cards that are the same kind of action, in the same account, from the same chat or piece of work
(its session), shown as one card whose one press decides them all, Grok Bot's queued approvals
stacked on one card per tool with "Allow all {count}". A group is read from each card's own
fields whenever it is shown or decided, never stored, so a card leaves its group the moment it
changes into one the floor keeps. A card the floor keeps (`action_decision.floor`), money and
credits, a click-only card and every kind with no group here keep a card of their own."""

import sqlite3
from typing import get_args

from atlas.api.contracts.card_groups import GroupKind
from atlas.approvals.approval_authority import click_only
from atlas.approvals.spend_approval import charge_of
from atlas.card_kinds import CardKind
from atlas.store.approvals import Card
from atlas.store.auto_review_blocks import alike_key
from atlas.tool_names import current_name
from atlas.tools.action_decision import floor
from atlas.tools.auto_review_calls import works_a_screen

# The kinds a group can hold, as the wire names them for the desktop to word.
_KINDS: frozenset[str] = frozenset(get_args(GroupKind.__value__))
# An email, Slack message or text: grouped only when it may go with no card at all.
_MESSAGES: frozenset[CardKind] = frozenset({"email.send", "slack.send", "imessage.send"})
# The held actions an Always allow may carry out with no card (`floor.clear_of_floor`).
_CLEAR_EDITS: frozenset[CardKind] = frozenset(
    {"crm.change", "notes.append", "calendar.change", "tool.action"}
)


def group_of(database: sqlite3.Connection, card: Card) -> str | None:
    """`card`'s group, the value every card decided together with it shares; None when it keeps
    a card of its own."""
    if card.kind not in _KINDS or click_only(card.kind, card.payload):
        return None
    if charge_of(card.kind, card.payload) is not None:
        return None
    same = _same_action(database, card)
    if same is None:
        return None
    account = card.connection_id or card.account
    return "|".join((card.session_id, card.kind, account, *same))


def _same_action(database: sqlite3.Connection, card: Card) -> tuple[str, ...] | None:
    """What else two cards of `card`'s kind must share to be the same kind of action; None when
    the floor keeps `card` on its own card."""
    if card.kind in _MESSAGES:
        return () if floor.send_clear(card.kind, card.payload) else None
    if card.kind == "browser.send":
        return () if floor.site_send_clear(card.payload) else None
    if card.kind in _CLEAR_EDITS:
        if not floor.clear_of_floor(card.kind, card.payload):
            return None
        # The tool a write runs, else the change it makes (a calendar change's create, update or
        # answer, and which answer: an accept and a decline don't share a yes).
        tool = card.payload.get("tool")
        if isinstance(tool, str):
            return (current_name(tool),)
        return (str(card.payload.get("action") or ""), str(card.payload.get("response") or ""))
    if card.kind == "auto_review.action":
        # The cards one Allow once already lets go together (`auto_review_cards.allow_alike`).
        alike = alike_key(database, card.id)
        if alike is None:
            return None
        tool, account, effect, site = alike
        if works_a_screen(tool) and not site:
            return None
        return (current_name(tool), account, effect, site)
    return None
