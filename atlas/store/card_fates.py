"""What became of one line of the Cards log, decided once (`fate`) from the
facts `cards_log` gathered from the store, with no database and no clock of its own. The order is
the rule: what the user did beats what Atlas did, which beats what nobody did; whether the user saw
the card splits only what nobody did, since only a seen card teaches."""

from dataclasses import dataclass
from typing import Literal

from atlas.store import card_expiry, execution_cards
from atlas.store.card_outcomes import THE_USERS_NO, OutcomeState

type Fate = Literal[
    # A draft saved to the user's Drafts counts as acted on as written.
    "acted as written",
    "acted after edits",
    "answered",
    # A Result: a rule, permission level or Auto Review let it go with nobody deciding.
    "went by itself",
    "dismissed",
    "set aside",
    # On screen, then left: ended unanswered, a Finding faded, or still waiting a day later.
    "seen and left",
    # Ended unanswered and never on screen: it teaches nothing.
    "never seen",
    # The user wrote on its thread themselves while it waited.
    "handled elsewhere",
    # Approved, and nothing went.
    "failed",
    "withdrawn by Atlas",
    "waiting",
    "no card",
    # Nothing brought, and the user then wrote on that thread themselves.
    "missed",
]

# Seconds a card may wait after it was first seen before it reads as seen and left.
LEFT_AFTER = 24 * 3600.0

type Withdrawn = Literal["moved on", "unanswered", "by Atlas"]

type Shape = Literal["finding", "question", "stuck"]


def withdrawn(reason: str | None) -> Withdrawn | None:
    """Which kind of withdrawal `reason` (`card_dismissals.withdrawn_reason`) is; None for the
    user's own Dismiss, which keeps none."""
    if reason is None:
        return None
    if reason == execution_cards.MOVED_ON:
        return "moved on"
    if card_expiry.unanswered_kind(reason) is not None:
        return "unanswered"
    return "by Atlas"


@dataclass(frozen=True)
class ApprovalFacts:
    outcome: OutcomeState
    result: bool
    edited: bool
    aside: bool
    seen_at: float | None
    user_wrote_while_open: bool
    # The Atlas card whose withdrawal took this card with it, and why; None when it wasn't.
    owner_withdrawn: Withdrawn | None


@dataclass(frozen=True)
class AtlasFacts:
    shape: Shape
    dismissed_by_user: bool
    withdrawn: Withdrawn | None
    answered: bool
    waits_now: bool
    aside: bool
    on_home: bool
    seen_at: float | None
    user_wrote_while_open: bool


@dataclass(frozen=True)
class NothingBrought:
    missed: bool


type Facts = ApprovalFacts | AtlasFacts | NothingBrought

_WENT: frozenset[OutcomeState] = frozenset({"went", "handed_back", "saved"})


def fate(facts: Facts, *, now: float) -> Fate:
    """The line's fate as of `now`. What the user did beats what Atlas did, which beats what
    nobody did; whether the user saw the card splits only what nobody did."""
    match facts:
        case NothingBrought(missed=missed):
            return "missed" if missed else "no card"
        case ApprovalFacts():
            return _approval(facts, now)
        case AtlasFacts():
            return _atlas(facts, now)


def _approval(facts: ApprovalFacts, now: float) -> Fate:
    state = facts.outcome
    if state in _WENT:
        if facts.result:
            return "went by itself"
        return "acted after edits" if facts.edited else "acted as written"
    if state in ("failed", "cant_tell"):
        return "failed"
    if state == "working":
        return "waiting"
    if state in THE_USERS_NO:
        return "dismissed"
    if facts.user_wrote_while_open or facts.owner_withdrawn == "moved on":
        return "handled elsewhere"
    if state == "waiting":
        return "set aside" if facts.aside else _waiting(facts.seen_at, now)
    if state in ("withdrawn", "superseded") and facts.owner_withdrawn != "unanswered":
        return "withdrawn by Atlas"
    return _left(facts.seen_at)


def _atlas(facts: AtlasFacts, now: float) -> Fate:
    if facts.dismissed_by_user:
        return "dismissed"
    if facts.answered:
        return "answered"
    if facts.withdrawn == "moved on" or facts.user_wrote_while_open:
        return "handled elsewhere"
    if facts.withdrawn == "by Atlas":
        return "withdrawn by Atlas"
    if facts.withdrawn == "unanswered":
        return _left(facts.seen_at)
    if facts.aside:
        return "set aside"
    if facts.waits_now or facts.on_home:
        return _waiting(facts.seen_at, now)
    return _left(facts.seen_at)


def _waiting(seen_at: float | None, now: float) -> Fate:
    return "seen and left" if seen_at is not None and now - seen_at >= LEFT_AFTER else "waiting"


def _left(seen_at: float | None) -> Fate:
    return "never seen" if seen_at is None else "seen and left"
