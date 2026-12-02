"""Authorization shared by an initial card approval and a retry of its recorded action."""

import sqlite3

from atlas.approvals import purchases, sales_quotes, spend_approval
from atlas.approvals.card_refusals import CardRefused as CardRefused
from atlas.approvals.spend_approval import PasskeyAssertion
from atlas.authority import AuthorityChanged
from atlas.card_kinds import CardKind, facts
from atlas.memory.addressing import as_you
from atlas.store import action_permissions, returned_cards
from atlas.store.approvals import Card, DecidedBy, JsonObject
from atlas.store.card_recipients import recipients
from atlas.store.left_out import left_out_among, refusal
from atlas.store.rolodex_people import LeftOut

# The refusals' words, which the desktop's fake engine says too (`CARD_REFUSALS` in the generated
# contract).
NEEDS_A_CLICK = "This one needs a click."
CHANGED = "This draft changed. Review the updated version. Nothing was sent."


def refusal_to_user(address: str, left: LeftOut) -> str:
    """A Left out `refusal` said to the user ("you said not to text her"), for where it reaches
    them as written: a card's alert, an API's error. Here, not in the store, since what reads the
    store from the connections and the device line never reaches memory."""
    return as_you(refusal(address, left), on_a_page=True)


class NeedsAClick(CardRefused):
    """A spoken approve on a click-only card: nothing changes."""

    def __init__(self) -> None:
        super().__init__(NEEDS_A_CLICK)


class Changed(CardRefused):
    """A decision or change on a version of the card the user no longer sees: nothing changes,
    and the window is told the card as it stands (`card_decisions`)."""

    def __init__(self) -> None:
        super().__init__(CHANGED)


def reconnect_first(lost_app: str) -> str:
    """The refusal of a yes on a card its lost connection holds, naming its app as the user knows
    it (`Connection.app_name`): "Reconnect Slack first.", "Reconnect Company CRM first."."""
    return f"Reconnect {lost_app} first."


def click_only(kind: CardKind, payload: JsonObject) -> bool:
    """Whether a card of this kind showing `payload` waits for the user's click, never a spoken
    approve: its kind is click-only, or it spends (`spend_approval.charge_of`) whatever its
    kind."""
    return facts(kind).click_only or spend_approval.charge_of(kind, payload) is not None


class NoSuchCard(CardRefused):
    pass


class AlreadyDecided(CardRefused):
    """A card is decided once: approved (then done) or dismissed."""


def check_revision(card: Card, expected_revision: int | None) -> None:
    """A stale review changes nothing, even if the card's current content is otherwise allowed."""
    if expected_revision is not None and card.content_revision != expected_revision:
        raise Changed()


def check_approval(
    database: sqlite3.Connection,
    card: Card,
    payload: JsonObject,
    *,
    now: float,
    by: DecidedBy | None,
    passkey: PasskeyAssertion | None = None,
) -> None:
    """Refuse an initial yes or retry that no longer has the required user authorization; on a
    card that spends, that is the user's press with `passkey` signed (`spend_approval.check`),
    checked last so every other refusal keeps its words."""
    try:
        action_permissions.check(database, card)
    except AuthorityChanged as error:
        raise CardRefused(str(error)) from error
    # A yes that can only fail would spend the user's decision on nothing. Atlas's own send under
    # a rule (`by` None) isn't refused: it is turned back and waits for the user.
    if by is not None and (lost := returned_cards.held_by(database, card)):
        raise CardRefused(reconnect_first(lost.app_name))
    if card.kind == "finance.buy" and purchases.provider(card.payload) == purchases.LINK:
        raise CardRefused("Allow or deny this purchase in Link: Atlas follows Link's answer.")
    if facts(card.kind).writes_to_people and (
        held := left_out_among(recipients(card.kind, payload, card.account))
    ):
        raise CardRefused(refusal_to_user(*held[0]))
    # A typed "send it" decides only the cards a spoken approve may.
    if by in ("spoken", "typed") and click_only(card.kind, payload):
        raise NeedsAClick()
    if card.kind == "sales.quote" and (
        held_back := sales_quotes.unpayable(database, payload, now=now)
    ):
        raise CardRefused(held_back)
    spend_approval.check(database, card, payload, passkey, by=by, now=now)
