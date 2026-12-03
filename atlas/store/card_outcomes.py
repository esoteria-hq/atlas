"""What became of a card, decided once from its stored state (`card_outcome`): where it stands
(waiting, working, went, saved, expired, cancelled by the user's new message, denied, dismissed,
withdrawn, failed, can't tell) and the reason behind it, kept as structure, never read back out of
its words: how long an expired card waited (`card_expiries`), a card the user's new message
cancelled (`card_cancellations`), an email saved to a mailbox's Drafts, naming the mailbox, and a
website card the user chose to send themselves, by where its hand-over stands
(`screen_hand_overs`, `screen_endings`).
The model's line (`harness.approval_outcomes`) and the card on the wire (`api.outcome_views`) both
read it, and so does every list of the cards the user turned down (`dismissed_by_the_user`)."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.card_kinds import CardKind, facts
from atlas.store import approvals, screen_endings, screen_hand_overs
from atlas.store.approvals import Card

# waiting: for the user. working: approved and under way, or in the user's hands as they send it
# themselves. went: done, or handed on to the provider. handed_back: one they took to send
# themselves and handed back, which nothing has confirmed went. saved: an email kept in the
# mailbox's Drafts instead of sent. expired, cancelled (by the user's new
# message), withdrawn: Atlas withdrew it. denied: the user's no to an action Atlas held (an app
# permission's Don't allow among them). dismissed: the user's no to any other card, or one they
# took to send themselves that didn't end done. failed: nothing went. cant_tell: Atlas can't tell
# whether it went.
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
    "failed",
    "cant_tell",
]

# What every email saved to Drafts before its mailbox was kept said ("Saved to your Gmail
# Drafts."), whichever mailbox it was.
_UNNAMED_MAILBOX = "Gmail"


@dataclass(frozen=True)
class Expired:
    """Nobody answered it in time. `waited` is how long it waited, in seconds; None for a card
    the release before expired after the upgrade, which kept none."""

    waited: float | None


@dataclass(frozen=True)
class Cancelled:
    """The user's new message in its chat cancelled it before anyone answered it."""


@dataclass(frozen=True)
class SavingToDrafts:
    """A save to the mailbox's Drafts, not a send: under way, or Atlas can't tell whether it
    saved."""


@dataclass(frozen=True)
class SavedToDrafts:
    """Saved to `mailbox`'s Drafts ("Gmail", "Outlook"); nothing was sent."""

    mailbox: str


@dataclass(frozen=True)
class SentYourself:
    """The user chose to send it themselves on the Screen (Send it myself), so Atlas never does:
    `holding` while the chat's hand-over still holds it, then how their Hand back ended it
    (`screen_endings`: done, skipped, closed); `unknown` for a card set aside before either was
    kept."""

    stage: Literal["holding", "done", "skipped", "closed", "unknown"]


# Where each stage leaves the card: under way in the user's hands, handed back with nothing
# confirming it went, or closed without going.
_SENT_YOURSELF: dict[str, OutcomeState] = {
    "holding": "working",
    "done": "handed_back",
    "skipped": "dismissed",
    "closed": "dismissed",
    "unknown": "dismissed",
}

# Why a card closed other than at the user's plain no: Atlas withdrew it itself, or the user is
# sending it themselves.
type Ending = Expired | Cancelled | SentYourself
type Reason = Ending | SavingToDrafts | SavedToDrafts


@dataclass(frozen=True)
class Outcome:
    state: OutcomeState
    reason: Reason | None = None


# The user's no, whatever the card held.
THE_USERS_NO: frozenset[OutcomeState] = frozenset({"denied", "dismissed"})


def card_outcome(card: Card, ending: Ending | None = None) -> Outcome:
    """What became of `card`, `ending` being why it closed other than at the user's plain no,
    when it did (`endings`)."""
    drafts = card.outcome or {}
    if drafts.get("saving_to_drafts"):
        if card.status == "dismissed":
            mailbox = drafts.get("mailbox")
            return Outcome("saved", SavedToDrafts(str(mailbox or _UNNAMED_MAILBOX)))
        return Outcome(_by_status(card), SavingToDrafts())
    if card.status == "dismissed":
        if isinstance(ending, SentYourself):
            return Outcome(_SENT_YOURSELF[ending.stage], ending)
        if card.decided_by is not None:
            return Outcome("denied" if facts(card.kind).family == "held_action" else "dismissed")
        match ending:
            case Expired():
                return Outcome("expired", ending)
            case Cancelled():
                return Outcome("cancelled", ending)
            case None:
                return Outcome("withdrawn")
    return Outcome(_by_status(card))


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
    """Why each of `cards` that closed other than at the user's plain no closed, by card id: one
    Atlas withdrew expired or was cancelled by the user's new message (the later of the two for a
    card kept as both, brought back between them before Bring back forgot an ending,
    `approvals.undismiss`); one the user chose to send themselves, how far its hand-over got
    (`sent_yourself`)."""
    return {**_withdrawn(database, cards), **sent_yourself(database, cards)}


def sent_yourself(database: sqlite3.Connection, cards: Sequence[Card]) -> dict[str, SentYourself]:
    """Each of `cards` the user chose to send themselves, by card id, at its stage: held while its
    chat's hand-over still asks for it, else ended as its Hand back kept it."""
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


def _withdrawn(database: sqlite3.Connection, cards: Sequence[Card]) -> dict[str, Ending]:
    withdrawn = [card.id for card in cards if card.status == "dismissed" and not card.decided_by]
    if not withdrawn:
        return {}
    marks = ", ".join("?" for _ in withdrawn)
    rows = database.execute(
        f"SELECT card_id, expired_at, waited, 'expired' FROM card_expiries"
        f" WHERE card_id IN ({marks})"
        f" UNION ALL SELECT card_id, cancelled_at, NULL, 'cancelled' FROM card_cancellations"
        f" WHERE card_id IN ({marks}) ORDER BY 2",
        (*withdrawn, *withdrawn),
    ).fetchall()
    # In time order, so the later one stands.
    return {
        card_id: Expired(waited) if why == "expired" else Cancelled()
        for card_id, _at, waited, why in rows
    }
