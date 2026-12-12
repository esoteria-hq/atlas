"""Authorization shared by an initial card approval and a retry of its recorded action."""

import sqlite3
from dataclasses import replace

from atlas.approvals import purchases, spend_approval
from atlas.approvals.card_refusals import CardRefused as CardRefused
from atlas.approvals.spend_approval import PasskeyAssertion
from atlas.authority import AuthorityChanged
from atlas.card_kinds import CardKind, facts
from atlas.memory.addressing import as_you
from atlas.store import action_permissions, campaign_bounces, returned_cards
from atlas.store import approvals as cards
from atlas.store.approvals import Card, DecidedBy, JsonObject
from atlas.store.card_recipients import recipients
from atlas.store.left_out import left_out_among, refusal
from atlas.store.rolodex_people import LeftOut

NEEDS_A_CLICK = "This one needs a click."
CHANGED = "This draft changed. Review the updated version. Nothing was sent."


def refusal_to_user(address: str, left: LeftOut) -> str:
    """A Left out `refusal` said to the user ("you said not to text her"), for a card's alert or
    an API's error."""
    return as_you(refusal(address, left), on_a_page=True)


class NeedsAClick(CardRefused):
    """A spoken approve on a click-only card: nothing changes."""

    def __init__(self) -> None:
        super().__init__(NEEDS_A_CLICK)


class Changed(CardRefused):
    """A decision or change on a version of the card the user no longer sees: nothing changes."""

    def __init__(self) -> None:
        super().__init__(CHANGED)


def reconnect_first(lost_app: str) -> str:
    return f"Reconnect {lost_app} first."


def click_only(kind: CardKind, payload: JsonObject) -> bool:
    """Whether the card waits for the user's click, never a spoken approve: its kind is click-only,
    or it spends whatever its kind."""
    return facts(kind).click_only or spend_approval.charge_of(kind, payload) is not None


class NoSuchCard(CardRefused):
    pass


class AlreadyDecided(CardRefused): ...


ALREADY_DISMISSED = "This card was already dismissed."
ALREADY_APPROVED = "This card was already approved."


def waiting_card(database: sqlite3.Connection, card_id: str) -> Card:
    card = cards.find_card(database, card_id)
    if card is None:
        raise NoSuchCard(f"No approval card {card_id!r}.")
    if card.status != "pending":
        raise already_decided(database, card_id)
    return card


def already_decided(database: sqlite3.Connection, card_id: str) -> AlreadyDecided:
    card = cards.find_card(database, card_id)
    if card is not None and card.status == "dismissed":
        return AlreadyDecided(ALREADY_DISMISSED)
    return AlreadyDecided(ALREADY_APPROVED)


def check_revision(card: Card, expected_revision: int | None) -> None:
    if expected_revision is not None and card.content_revision != expected_revision:
        raise Changed()


def target_card(card: Card, payload: JsonObject) -> Card:
    """`card` with its connection and account updated when an email edit switches accounts."""
    if card.kind != "email.send":
        return card
    target_conn = payload.get("from_connection_id")
    if not isinstance(target_conn, str) or not target_conn or target_conn == card.connection_id:
        return card
    target_account = str(payload.get("from_account") or payload.get("from_address") or card.account)
    return replace(card, connection_id=target_conn, account=target_account)


def check_approval(
    database: sqlite3.Connection,
    card: Card,
    payload: JsonObject,
    *,
    now: float,
    by: DecidedBy | None,
    passkey: PasskeyAssertion | None = None,
) -> None:
    """Refuse a yes or retry that lacks the user's authorization; a spending card's passkey is
    checked last, so every other refusal keeps its words."""
    effective = target_card(card, payload)
    try:
        action_permissions.check(database, effective)
    except AuthorityChanged as error:
        raise CardRefused(str(error)) from error
    if by is not None and (lost := returned_cards.held_by(database, effective)):
        raise CardRefused(reconnect_first(lost.app_name))
    if card.kind == "finance.buy" and purchases.provider(card.payload) == purchases.LINK:
        raise CardRefused("Allow or deny this purchase in Link: Atlas follows Link's answer.")
    if facts(card.kind).writes_to_people and (
        held := left_out_among(recipients(card.kind, payload, effective.account))
    ):
        raise CardRefused(refusal_to_user(*held[0]))
    if card.kind == "email.send" and (
        bounced := campaign_bounces.bounced_among(
            database, recipients(card.kind, payload, effective.account)
        )
    ):
        raise CardRefused(campaign_bounces.refusal(bounced))
    if by in ("spoken", "typed") and click_only(card.kind, payload):
        raise NeedsAClick()
    spend_approval.check(database, card, payload, passkey, by=by, now=now)
