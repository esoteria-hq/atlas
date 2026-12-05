"""Every held action reads as one approval card: Deny, Always allow, Allow once
(`docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md`), or Deny and Allow on one that
can't be always-allowed. Always allow on an Auto Review card saves its rule; on one the user's
permission level held, it switches that account's action to Always allow; on one asking to use an
app on the user's Mac, it allows that app from now on (`mac_app_cards`), and that card's yes says
Allow, its no Don't allow. A text card, not a held action, takes it too ("Always
allow Sam Ortiz"): it carries that one person with the send, added to the allowed recipients once
the text went (`text_always`). The floor and money never take it. How each kind of card reads and
what its Always allow does is its kind's `KindPolicy` (`held_policies`), in its entry in
`kind_views` (`policy`)."""

import sqlite3

from atlas.api import draft_mode, kind_views
from atlas.api.held_policies import ALLOW, ALWAYS_ON_THE_FLOOR, KindPolicy, computer_of
from atlas.approvals import approvals
from atlas.card_kinds import CardKind
from atlas.connector_tiles import mac_app_tile
from atlas.store import mac_execution
from atlas.store.approvals import Card

ALWAYS_ALLOW = "Always allow"
NEVER_ALLOWED = (
    "The user chose Never allow for commands on that computer, so nothing ran, and none will until"
    f" Execution is changed in the Commands drawer ({mac_app_tile('Commands')})."
)


def never_allow(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    """Set the held command's computer to Never allow. Refuse other kinds."""
    computer = computer_of(card)
    if computer is None:
        raise approvals.CardRefused("Only a command for your computer can be set to Never allow.")
    mac_execution.set_mode(database, computer, "never", now=now)


def policy(kind: CardKind) -> KindPolicy:
    """How a card of `kind` reads and what its Always allow does."""
    return kind_views.view_of(kind).held


def yes_word(card: Card, always: bool) -> str | None:
    """A held card's yes: Allow once only beside Always allow (`always`), else Allow
    (`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`, 2026-11-02); always
    Allow on one asking to use an app on the user's Mac, whose Allow lasts the request. None for a
    card that keeps its own."""
    words = policy(card.kind).yes
    if words is None:
        return None
    return words.beside_always if always else words.alone


def offers_always(card: Card, paused_by_rule: str | None) -> bool:
    """Whether the card's Always allow can be pressed: never on one the user's own Ask first rule
    paused (`paused_by_rule`), since that rule asked to be checked with."""
    return paused_by_rule is None and policy(card.kind).offers_always(card)


def check_always(database: sqlite3.Connection, card: Card) -> None:
    """Refuse Always allow before anything changes: raises approvals.CardRefused for a card that
    can't take it."""
    if draft_mode.paused_by_rule(database, card) is not None:
        raise approvals.CardRefused(ALWAYS_ON_THE_FLOOR)
    kind = policy(card.kind)
    if kind.check_always is not None:
        kind.check_always(database, card)
    elif not kind.offers_always(card):
        raise approvals.CardRefused(ALWAYS_ON_THE_FLOOR)


def always_allow(database: sqlite3.Connection, card: Card, *, now: float) -> None:
    """What Always allow on `card` keeps from now on; `check_always` refused any other card."""
    keep = policy(card.kind).always_allow
    assert keep is not None
    keep(database, card, now)


def risk(card: Card) -> str | None:
    """What to know about the held action before allowing it, its risk line; None when
    nothing stands out."""
    return policy(card.kind).risk(card)


def always_allowed(database: sqlite3.Connection, card: Card) -> bool:
    """Whether the user pressed Always allow on the held action: its Auto Review block says so,
    or its account's action is now Always allow, or it allowed an app on their Mac from then on."""
    return policy(card.kind).always_allowed(database, card)


def pressed_yes(database: sqlite3.Connection, card: Card) -> str:
    """The yes key the user pressed on the held card they allowed: Always allow, else the card's
    yes word as it showed (Allow once beside Always allow, else Allow)."""
    if always_allowed(database, card):
        return ALWAYS_ALLOW
    always = offers_always(card, draft_mode.paused_by_rule(database, card))
    return yes_word(card, always) or ALLOW
