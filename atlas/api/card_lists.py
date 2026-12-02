"""The approval cards each place lists, as the user sees them now (`card_views`): those a tool
call proposed, those still waiting of the work a session's run feeds, every card waiting on
Approvals (or set aside with Not now), and a session's cards by the call that proposed them. A
Subagent's withheld card is never listed: it went back to the Subagent as a draft."""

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
    find_card,
    recent_actions,
    waiting_cards,
)


def proposed_by(
    database: sqlite3.Connection, clock: Callable[[], datetime]
) -> Callable[[str, str], list[ApprovalCard]]:
    """The cards a tool call proposed, by session and call id, as live runs publish them. A
    Subagent's withheld card is never published: it went back to the Subagent as a draft."""
    return lambda session_id, call_id: cards_viewed(
        database,
        [
            card
            for card in cards_of_call(database, session_id, call_id)
            if not review_visibility.hidden(database, card.id) and not _withheld(database, card)
        ],
        now=clock().timestamp(),
    )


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
        return cards_viewed(
            database,
            [
                card
                for card_id in execution_cards.reviews(database, work)
                if (card := find_card(database, card_id)) is not None
                and card.status == "pending"
                and not review_visibility.hidden(database, card.id)
            ],
            now=clock().timestamp(),
        )

    return waiting


def _withheld(database: sqlite3.Connection, card: Card) -> bool:
    proposer = action_reviews.task_for(database, card.id)
    return card.status == "dismissed" and proposer is not None and proposer.parent_id is not None


def cards_waiting(
    database: sqlite3.Connection,
    *,
    now: float,
    set_aside: bool = False,
    include_recent: bool = False,
) -> list[ApprovalCard]:
    """Every card waiting for the user, from any session, newest first (the Approvals page), but
    those set aside by Not now until their morning comes; with `set_aside`, only those."""
    waiting = [
        card for card in waiting_cards(database) if not review_visibility.hidden(database, card.id)
    ]
    # A card whose yes failed with nothing gone needs the user too, as a stuck card.
    failed = [
        card
        for card in failed_cards.waiting(database)
        if not review_visibility.hidden(database, card.id)
    ]
    aside = approval_attention.until(database, [card.id for card in [*waiting, *failed]])
    if set_aside:
        return cards_viewed(
            database, [card for card in [*waiting, *failed] if card.id in aside], now=now
        )
    visible = [card for card in [*waiting, *failed] if card.id not in aside]
    if include_recent:
        # A card set aside stays off until its morning, though it is recent.
        known = {card.id for card in visible} | set(aside)
        visible.extend(
            card
            for card in recent_actions(database)
            if card.id not in known
            and not review_visibility.hidden(database, card.id)
            and not _withheld(database, card)
        )
    return cards_viewed(database, visible, now=now)


def session_cards(
    database: sqlite3.Connection, session_id: str, *, now: float
) -> dict[str, list[ApprovalCard]]:
    """Every card of the session as it stands `now`, by the tool call that proposed it: a
    Subagent's card, waiting in this chat, by the chat's Task call that started the Subagent,
    as Grok Bot's helpers pass their approval cards up to the chat
    (`~/code/grok-re/system-prompt/cards/CARD-TYPES.md:327`)."""
    by_call: dict[str, list[ApprovalCard]] = {}
    shown = [
        card
        for card in cards_of_session(database, session_id)
        if not review_visibility.hidden(database, card.id)
    ]
    for card, viewed in zip(shown, cards_viewed(database, shown, now=now), strict=True):
        by_call.setdefault(_placed_by(database, card, session_id), []).append(viewed)
    return by_call


def _placed_by(database: sqlite3.Connection, card: Card, session_id: str) -> str:
    proposer = action_reviews.task_for(database, card.id)
    started = delegating_calls.started_in(database, proposer, session_id) if proposer else None
    return started or card.tool_call_id
