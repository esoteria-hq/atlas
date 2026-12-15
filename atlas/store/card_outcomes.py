"""What became of a card, decided once from its stored state (`card_outcome`): where it stands and
the reason behind it, kept as structure, never read back out of its words."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.card_kinds import CardKind, facts
from atlas.store import approvals, screen_endings, screen_hand_overs
from atlas.store.approvals import Card
from atlas.store.db import transaction

# working: approved and under way, or in the user's hands. went: done or handed to the provider.
# handed_back: the user took it to send and handed it back, unconfirmed. saved: kept in Drafts.
# withdrawn: by Atlas. superseded: replaced by a newer draft in the same chat. denied: the user's
# no to a held action. dismissed: their no to any other card. cant_tell: Atlas can't tell whether
# it went.
type OutcomeState = Literal[
    "waiting",
    "working",
    "went",
    "handed_back",
    "saved",
    "expired",
    "cancelled",
    "denied",
    "dismissed",
    "withdrawn",
    "superseded",
    "failed",
    "cant_tell",
]


@dataclass(frozen=True)
class Expired:
    """Nobody answered it in time. `waited` is how long it waited, in seconds; None when it wasn't
    kept."""

    waited: float | None


@dataclass(frozen=True)
class Cancelled:
    """The user's new message in its chat cancelled it before anyone answered it."""


@dataclass(frozen=True)
class Superseded:
    """A newer draft in the same chat replaced this waiting card."""

    by_card_id: str


@dataclass(frozen=True)
class SavingToDrafts:
    """A save to the mailbox's Drafts, not a send: under way, or Atlas can't tell whether it
    saved."""


@dataclass(frozen=True)
class SavedToDrafts:
    mailbox: str


@dataclass(frozen=True)
class SentYourself:
    """The user chose to send it themselves on the Screen (Send it myself): `holding` while the
    chat's hand-over still holds it, then how their Hand back ended it; `unknown` for a card set
    aside before either was kept."""

    stage: Literal["holding", "done", "skipped", "closed", "expired", "unknown"]


_SENT_YOURSELF: dict[str, OutcomeState] = {
    "holding": "working",
    "done": "handed_back",
    "skipped": "dismissed",
    "closed": "dismissed",
    "expired": "expired",
    "unknown": "dismissed",
}

type Ending = Expired | Cancelled | Superseded | SentYourself
type Reason = Ending | SavingToDrafts | SavedToDrafts


@dataclass(frozen=True)
class Outcome:
    state: OutcomeState
    reason: Reason | None = None


THE_USERS_NO: frozenset[OutcomeState] = frozenset({"denied", "dismissed"})


def card_outcome(card: Card, ending: Ending | None = None) -> Outcome:
    """What became of `card`, `ending` being why it closed other than at the user's plain no,
    when it did (`endings`)."""
    drafts = card.outcome or {}
    if drafts.get("saving_to_drafts") and card.status != "pending":
        if card.status == "dismissed":
            return Outcome("saved", SavedToDrafts(str(drafts["mailbox"])))
        return Outcome(_by_status(card), SavingToDrafts())
    if card.status == "dismissed":
        return _dismissed_outcome(card, ending, drafts)
    return Outcome(_by_status(card))


def _dismissed_outcome(card: Card, ending: Ending | None, drafts: dict[str, object]) -> Outcome:
    if isinstance(ending, SentYourself):
        return Outcome(_SENT_YOURSELF[ending.stage], ending)
    if card.decided_by is not None:
        return Outcome("denied" if facts(card.kind).family == "held_action" else "dismissed")
    match ending:
        case Expired():
            return Outcome("expired", ending)
        case Cancelled():
            return Outcome("cancelled", ending)
        case Superseded():
            return Outcome("superseded", ending)
        case None:
            if superseded_by := drafts.get("superseded_by"):
                return Outcome("superseded", Superseded(str(superseded_by)))
            return Outcome("withdrawn")


def _by_status(card: Card) -> OutcomeState:
    match card.status:
        case "pending":
            return "waiting"
        case "sending":
            return "working"
        case "sent":
            return "went"
        case "failed":
            return "failed"
        case "unknown":
            return "cant_tell"
        case "dismissed":
            return "withdrawn"


def dismissed_by_the_user(
    database: sqlite3.Connection, *, since: float = 0.0, kind: CardKind | None = None
) -> list[Card]:
    """The cards the user turned down since `since` (of `kind`, when given) and hasn't brought
    back, newest first: never one Atlas withdrew itself, an email they saved to Drafts, nor one
    they chose to send themselves and are sending or sent (`sent_yourself`)."""
    dismissed = approvals.dismissed_since(database, since=since, kind=kind)
    yours = sent_yourself(database, dismissed)
    return [
        card for card in dismissed if card_outcome(card, yours.get(card.id)).state in THE_USERS_NO
    ]


def endings(database: sqlite3.Connection, cards: Sequence[Card]) -> dict[str, Ending]:
    """Why each of `cards` that closed other than at the user's plain no closed, by card id:
    expired or cancelled for one Atlas withdrew (the later, for one kept as both), or how far its
    hand-over got for one the user chose to send themselves."""
    return {**_withdrawn(database, cards), **sent_yourself(database, cards)}


def sent_yourself(database: sqlite3.Connection, cards: Sequence[Card]) -> dict[str, SentYourself]:
    yours = [
        card
        for card in cards
        if card.status == "dismissed" and card.problem == screen_hand_overs.DOING_IT_YOURSELF
    ]
    held: set[str] = set()
    ended: dict[str, screen_endings.Ending] = {}
    for session_id in {card.session_id for card in yours}:
        if hand_over := screen_hand_overs.of_session(database, session_id):
            held.update(hand_over.asks)
        ended.update(
            (each.ask, each.ending) for each in screen_endings.of_session(database, session_id)
        )
    return {
        card.id: SentYourself("holding" if card.id in held else ended.get(card.id, "unknown"))
        for card in yours
    }


def mark_superseded(database: sqlite3.Connection, card_id: str, by_card_id: str) -> None:
    """Stamp a dismissed card's outcome with the newer draft card that superseded it."""
    with transaction(database):
        database.execute(
            "UPDATE approvals SET outcome = json_set(COALESCE(outcome, '{}'), '$.superseded_by', ?)"
            " WHERE id = ? AND status = 'dismissed' AND decided_by IS NULL",
            (by_card_id, card_id),
        )


def _withdrawn(database: sqlite3.Connection, cards: Sequence[Card]) -> dict[str, Ending]:
    withdrawn_cards = [card for card in cards if card.status == "dismissed" and not card.decided_by]
    if not withdrawn_cards:
        return {}
    superseded: dict[str, Ending] = {
        card.id: Superseded(str(by_id))
        for card in withdrawn_cards
        if card.outcome and (by_id := card.outcome.get("superseded_by"))
    }
    withdrawn = [card.id for card in withdrawn_cards]
    marks = ", ".join("?" for _ in withdrawn)
    rows = database.execute(
        f"SELECT card_id, expired_at, waited, 'expired' FROM card_expiries"
        f" WHERE card_id IN ({marks})"
        f" UNION ALL SELECT card_id, cancelled_at, NULL, 'cancelled' FROM card_cancellations"
        f" WHERE card_id IN ({marks}) ORDER BY 2",
        (*withdrawn, *withdrawn),
    ).fetchall()
    return {
        **superseded,
        **{
            card_id: Expired(waited) if why == "expired" else Cancelled()
            for card_id, _at, waited, why in rows
        },
    }
