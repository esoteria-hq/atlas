"""A reply the user dismissed stays dismissed, and one they saved to Drafts stays there: the email
card Atlas proposes again that repeats a reply the user turned down or saved to their mailbox's
Drafts (`repeats`, which says which, as the card's outcome reads it), from the same account, on
the same thread, to the same people, answering the same email. However long ago they decided it,
a newer email on the thread is news, so a reply to it is no repeat. A new email with no thread is
never one: nothing could arrive to bring it back. Atlas withdrawing a card is no decision of the
user's."""

import sqlite3
from dataclasses import dataclass
from typing import cast

from atlas.store import approvals
from atlas.store.approvals import Card
from atlas.store.card_outcomes import THE_USERS_NO, Outcome, card_outcome


@dataclass(frozen=True)
class Repeated:
    """The reply a card proposes again: `earlier`, which became `outcome`, the user's no or
    saved to Drafts."""

    earlier: Card
    outcome: Outcome


def repeats(database: sqlite3.Connection, card: Card) -> Repeated | None:
    """The reply the user dismissed or saved to Drafts that `card` proposes again, the newest;
    None when there is none (any card but a reply on a thread included)."""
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
    """Same account, thread and people, answering the same email. Unknown is judged against the
    repeat: a dismissed reply whose thread couldn't be read blocks nothing, while a reply now
    whose thread can't be read shows no newer email, so it may be the same."""
    answered_then, answered_now = _answering(dismissed), _answering(card)
    return (
        dismissed.connection_id == card.connection_id
        and dismissed.payload.get("thread_id") == card.payload.get("thread_id")
        and _people(dismissed) == _people(card)
        and answered_then is not None
        and answered_now in {None, answered_then}
    )


def _people(card: Card) -> frozenset[str]:
    """Everyone the email goes to, by address."""
    return frozenset(
        str(address).strip().lower()
        for field in ("to", "cc", "bcc")
        if isinstance(addresses := card.payload.get(field), list)
        for address in cast(list[object], addresses)
    )


def _answering(card: Card) -> str | None:
    """The id of the email a reply answers; None when its thread couldn't be read."""
    replying_to = card.payload.get("replying_to")
    if not isinstance(replying_to, dict):
        return None
    message_id = cast(dict[str, object], replying_to).get("message_id")
    return message_id if isinstance(message_id, str) and message_id else None
