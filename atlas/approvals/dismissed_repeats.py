"""A reply the user dismissed stays dismissed, and one they saved to Drafts stays there."""

import sqlite3
from dataclasses import dataclass
from typing import cast

from atlas.store import approvals
from atlas.store.approvals import Card
from atlas.store.card_outcomes import THE_USERS_NO, Outcome, card_outcome


@dataclass(frozen=True)
class Repeated:
    earlier: Card
    outcome: Outcome


def repeats(database: sqlite3.Connection, card: Card) -> Repeated | None:
    """The newest reply the user dismissed or saved to Drafts that `card` proposes again; None
    when there is none."""
    if card.kind != "email.send" or not card.payload.get("thread_id"):
        return None
    return next(
        (
            Repeated(earlier, outcome)
            for earlier in approvals.dismissed_since(database, kind="email.send")
            if (outcome := card_outcome(earlier)).state in THE_USERS_NO | {"saved"}
            and _same_reply(earlier, card)
        ),
        None,
    )


def _same_reply(dismissed: Card, card: Card) -> bool:
    answered_then, answered_now = _answering(dismissed), _answering(card)
    unread_then_blocks_nothing = answered_then is None
    unread_now_shows_no_newer_email = answered_now is None
    return (
        dismissed.connection_id == card.connection_id
        and dismissed.payload.get("thread_id") == card.payload.get("thread_id")
        and _people(dismissed) == _people(card)
        and not unread_then_blocks_nothing
        and (unread_now_shows_no_newer_email or answered_now == answered_then)
    )


def _people(card: Card) -> frozenset[str]:
    return frozenset(
        str(address).strip().lower()
        for field in ("to", "cc", "bcc")
        if isinstance(addresses := card.payload.get(field), list)
        for address in cast(list[object], addresses)
    )


def _answering(card: Card) -> str | None:
    """None when the reply's thread couldn't be read."""
    replying_to = card.payload.get("replying_to")
    if not isinstance(replying_to, dict):
        return None
    message_id = cast(dict[str, object], replying_to).get("message_id")
    return message_id if isinstance(message_id, str) and message_id else None
