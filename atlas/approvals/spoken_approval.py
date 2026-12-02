"""Spoken admission on a card the user asked for, confirmed the first three times per kind."""

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.approvals.approval_authority import NeedsAClick, click_only
from atlas.store import spoken_approvals
from atlas.store.approvals import Card, LitBy
from atlas.store.spoken_approvals import Challenge

# On since V7b, once every desktop on main sends `lit`: a spoken yes or dismiss without one, as an
# older desktop sends it, needs a click. Off, such a decide went as it did before V7.
SPOKEN_NEEDS_LIT = True


@dataclass(frozen=True)
class Accepted:
    pass


@dataclass(frozen=True)
class ConfirmRequired:
    card: Card
    challenge: Challenge | None


def admit(
    database: sqlite3.Connection,
    card: Card,
    decision: Literal["approve", "dismiss"],
    *,
    lit: LitBy | None,
    confirm_id: str | None,
    now: float,
) -> Accepted | ConfirmRequired:
    """Admit one spoken intent within the ordinary decision's transaction.

    `card` holds validated effective edits. A challenge result must commit before the API
    refuses. An accepted result's writes commit or roll back with the card and receipt.
    """
    if lit is None and not SPOKEN_NEEDS_LIT:
        return Accepted()
    if lit is None or click_only(card.kind, card.payload):
        raise NeedsAClick()
    if lit == "drafted" and not spoken_approvals.drafted_in_latest_run(database, card):
        raise NeedsAClick()
    if decision == "dismiss":
        spoken_approvals.accepted(database, card, lit, confirmed=False)
        return Accepted()
    effect = _effect(card)
    if confirm_id is not None:
        if not spoken_approvals.consume(database, confirm_id, card, effect, lit, now=now):
            return ConfirmRequired(card, None)
        spoken_approvals.accepted(database, card, lit, confirmed=True)
        return Accepted()
    if spoken_approvals.counts(database).get(card.kind, 0) < 3:
        return ConfirmRequired(
            card, spoken_approvals.challenge(database, card, effect, lit, now=now)
        )
    spoken_approvals.accepted(database, card, lit, confirmed=False)
    return Accepted()


def _effect(card: Card) -> str:
    body = json.dumps(
        [card.kind, card.connection_id, card.account, card.payload], sort_keys=True
    ).encode()
    return hashlib.sha256(body).hexdigest()
