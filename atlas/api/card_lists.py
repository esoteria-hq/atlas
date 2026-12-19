"""The approval cards each place lists, as the user sees them now (`card_views`): those a tool
call proposed, those still waiting of the work a session's run feeds, every card waiting on
Approvals (or set aside with Not now), and a session's cards by the call that proposed them."""

import sqlite3
from collections.abc import Callable
from datetime import datetime

from atlas.api.card_views import cards_viewed
from atlas.api.contracts.approvals import ApprovalCard
from atlas.store import (
    action_reviews,
    approval_attention,
    delegating_calls,
    execution_cards,
    failed_cards,
    review_visibility,
    tasks,
)
from atlas.store.approvals import (
    Card,
    cards_of_call,
    cards_of_session,
    find_cards,
    recent_actions,
    waiting_cards,
)


def _visible(database: sqlite3.Connection, cards: list[Card]) -> list[Card]:
    if not cards:
        return []
    hidden = review_visibility.hidden_cards(database, [card.id for card in cards])
    return [card for card in cards if card.id not in hidden]


def _not_withheld(database: sqlite3.Connection, cards: list[Card]) -> list[Card]:
    dismissed = [card.id for card in cards if card.status == "dismissed"]
    if not dismissed:
        return cards
    proposers = action_reviews.tasks_for(database, dismissed)
    return [
        card
        for card in cards
        if not (
            card.status == "dismissed"
            and (proposer := proposers.get(card.id)) is not None
            and proposer.parent_id is not None
        )
    ]


def proposed_by(
    database: sqlite3.Connection, clock: Callable[[], datetime]
) -> Callable[[str, str], list[ApprovalCard]]:
    """The cards a tool call proposed, by session and call id, as live runs publish them. A
    Subagent's withheld card is never published: it went back to the Subagent as a draft."""

    def listed(session_id: str, call_id: str) -> list[ApprovalCard]:
        found = _not_withheld(
            database, _visible(database, cards_of_call(database, session_id, call_id))
        )
        return cards_viewed(database, found, now=clock().timestamp())

    return listed


def work_cards_by(
    database: sqlite3.Connection, clock: Callable[[], datetime]
) -> Callable[[str], list[ApprovalCard]]:
    """The approval cards still waiting of the work a session's run feeds (its execution card's
    reviews), as they read now: Atlas's Grow, Save or Answer for the work is on each."""

    def waiting(session_id: str) -> list[ApprovalCard]:
        task = tasks.current(database, session_id)
        work = execution_cards.owning_card(database, task.id) if task else None
        if work is None:
            return []
        pending = [
            card
            for card in find_cards(database, execution_cards.reviews(database, work))
            if card.status == "pending"
        ]
        return cards_viewed(database, _visible(database, pending), now=clock().timestamp())

    return waiting


def cards_waiting(
    database: sqlite3.Connection,
    *,
    now: float,
    set_aside: bool = False,
    include_recent: bool = False,
) -> list[ApprovalCard]:
    """Every card waiting for the user, from any session, newest first (the Approvals page), but
    those set aside by Not now until their morning comes; with `set_aside`, only those."""
    candidates = [*waiting_cards(database), *failed_cards.waiting(database)]
    active = _visible(database, candidates)
    aside = approval_attention.until(database, [card.id for card in active])
    if set_aside:
        return cards_viewed(database, [card for card in active if card.id in aside], now=now)
    visible = [card for card in active if card.id not in aside]
    if include_recent:
        known = {card.id for card in visible} | set(aside)
        recent = [card for card in recent_actions(database) if card.id not in known]
        visible.extend(_not_withheld(database, _visible(database, recent)))
    return cards_viewed(database, visible, now=now)


def session_cards(
    database: sqlite3.Connection, session_id: str, *, now: float
) -> dict[str, list[ApprovalCard]]:
    """Every card of the session as it stands `now`, by the tool call that proposed it: a
    Subagent's card, waiting in this chat, by the chat's Task call that started the Subagent:
    a helper passes its approval cards up to the chat."""
    by_call: dict[str, list[ApprovalCard]] = {}
    shown = _visible(database, cards_of_session(database, session_id))
    proposers = action_reviews.tasks_for(database, [card.id for card in shown])
    for card, viewed in zip(shown, cards_viewed(database, shown, now=now), strict=True):
        proposer = proposers.get(card.id)
        started = delegating_calls.started_in(database, proposer, session_id) if proposer else None
        by_call.setdefault(started or card.tool_call_id, []).append(viewed)
    return by_call
