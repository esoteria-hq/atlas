"""Card groups (docs/adr/2026-11-09-one-card-for-many-approvals.md): the
cards that are the same kind of action, in the same account, from the same chat or piece of work
(its session), shown as one card whose one press decides them all, queued approvals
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
from atlas.store import chat_areas, sessions
from atlas.store.approvals import Card
from atlas.store.auto_review_blocks import alike_key
from atlas.tool_names import current_name
from atlas.tools.action_decision import floor
from atlas.tools.auto_review_calls import works_a_screen
from atlas.work_areas import WorkArea

_UNSET = object()
_KINDS: frozenset[str] = frozenset(get_args(GroupKind.__value__))
_MESSAGES: frozenset[CardKind] = frozenset({"email.send", "slack.send", "imessage.send"})
_CLEAR_EDITS: frozenset[CardKind] = frozenset(
    {"crm.change", "notes.append", "calendar.change", "tool.action"}
)


def group_of(
    database: sqlite3.Connection,
    card: Card,
    *,
    area: WorkArea | None | object = _UNSET,
    source: str | None | object = _UNSET,
) -> str | None:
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
    session_source = (
        sessions.sources(database, [card.session_id]).get(card.session_id)
        if source is _UNSET
        else source
    )
    if session_source in (None, "chat"):
        return "|".join((card.session_id, card.kind, account, *same))
    card_area = (
        card.area or chat_areas.area_of(database, card.session_id) if area is _UNSET else area
    )
    area_part = (f"area:{card_area}",) if card_area else ()
    return "|".join(("own_work", card.kind, account, *same, *area_part))


def _same_action(database: sqlite3.Connection, card: Card) -> tuple[str, ...] | None:
    if card.kind in _MESSAGES:
        return () if floor.send_clear(card.kind, card.payload) else None
    if card.kind == "browser.send":
        return () if floor.site_send_clear(card.payload) else None
    if card.kind in _CLEAR_EDITS:
        if not floor.clear_of_floor(card.kind, card.payload):
            return None
        tool = card.payload.get("tool")
        if isinstance(tool, str):
            return (current_name(tool),)
        return (str(card.payload.get("action") or ""), str(card.payload.get("response") or ""))
    if card.kind == "auto_review.action":
        alike = alike_key(database, card.id)
        if alike is None:
            return None
        tool, account, effect, site = alike
        if works_a_screen(tool) and not site:
            return None
        return (current_name(tool), account, effect, site)
    return None
