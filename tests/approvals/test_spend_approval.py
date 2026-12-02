"""The floor under every card that spends money or credits (a purchase, a credit spend, a Sales
quote's Pay and start): it shows the shop, the exact amount and the payment method, and goes only
with the user's Approve plus a signature from the passkey they registered on that computer, over
a one-time challenge the engine issued for exactly that card, revision, amount and shop. Nothing
else pays: no spoken approve, no approve without the signature, no scoped run (an Always allow
level, a rule, Auto Review), no signature over another card or an old amount, no second use."""

import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.approvals import spend_approval
from atlas.approvals.approvals import CardRefused, NeedsAClick, approve
from atlas.approvals.spend_approval import Charge, NeedsAPasskey, PasskeyAssertion
from atlas.card_kinds import CardKind
from atlas.store import passkeys
from atlas.store.approvals import Card, create_card, find_card
from atlas.store.db import connect
from tests.fakes.fake_passkey import FakePasskey

NOW = 1_000.0
RAMP_PURCHASE: dict[str, Any] = {
    "provider": "ramp",
    "item": "SaaStr Annual 2027 ticket",
    "merchant": "SaaStr",
    "merchant_url": "https://saastr.example",
    "amount": {"amount_minor": 39900, "currency": "USD", "display": "$399.00"},
    "card": {"fund_id": "fund-software", "name": "Ramp Agent Card (Software)"},
}
APOLLO_EMAILS: dict[str, Any] = {
    "app": "Apollo",
    "work": "apollo.emails",
    "action": "Get work emails",
    "prospect_list": "Fintech VPs",
    "count": 40,
    "most": 50,
    "unit": "people",
    "credits_each": 1.0,
    "estimated_credits": 40.0,
    "balance": 500.0,
}
SIGNALHIRE_LOOKUP: dict[str, Any] = {
    "app": "SignalHire",
    "work": "app.action",
    "action": "Find contact",
    "estimated_credits": 2.0,
    "up_to": True,
    "balance": 90.0,
}
QUOTE: dict[str, Any] = {"who": "Fintech VPs", "lines": [], "maximum": 12_500_000}
# Finance cards (`finance.write`) as `finance_cards.proposing` makes them.
STRIPE_REFUND: dict[str, Any] = {
    "provider": "stripe",
    "app": "Stripe",
    "action": "refund",
    "arguments": {"charge_id": "ch_1"},
    "summary": "Refund $50.00 of charge ch_1",
    "money": {"amount_minor": 5000, "currency": "USD", "display": "$50.00"},
}
STRIPE_PRICE_CHANGE: dict[str, Any] = {
    **STRIPE_REFUND,
    "action": "subscription_price_change",
    "arguments": {"subscription_id": "sub_1", "item_id": "si_1", "price_id": "price_2"},
    "summary": "Change the price of sub_1",
    "money": None,
}
STRIPE_CUSTOMER: dict[str, Any] = {
    **STRIPE_REFUND,
    "action": "customer_create",
    "arguments": {"name": "Acme", "email": "ap@acme.com"},
    "summary": "Make the Stripe customer Acme",
    "money": None,
}

# A custom MCP server's tool the effect check read as spending (`custom_mcp.call`'s card).
MCP_SPEND: dict[str, Any] = {
    "tool": "apps_api_call",
    "arguments": {"app": "custom_mcp", "action": "buy_credits", "arguments": {"pack": "large"}},
    "context": {"provider": "custom_mcp", "account": "Acme Billing", "effect": {"kind": "spend"}},
}
MCP_CHANGE: dict[str, Any] = {
    **MCP_SPEND,
    "context": {"provider": "custom_mcp", "account": "Acme Billing", "effect": {"kind": "change"}},
}
# A website button the cloud computer parked as a send (`site_sends.propose`'s card).
SITE_PAYS: dict[str, Any] = {
    "site": "Notion",
    "button": "Start subscription",
    "total": "Total due today $96.00",
}
SITE_SENDS: dict[str, Any] = {"site": "Notion", "button": "Send invite"}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        database.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('s1', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        database.commit()
        yield database


@pytest.fixture
def mac(database: sqlite3.Connection) -> FakePasskey:
    passkey = FakePasskey()
    passkeys.register(
        database, passkey.device_id, base64.b64decode(passkey.public_key), "es256", now=1.0
    )
    return passkey


def card(database: sqlite3.Connection, kind: CardKind, payload: dict[str, Any]) -> Card:
    return create_card(
        database,
        session_id="s1",
        tool_call_id="call-1",
        connection_id="c1",
        account="Ramp",
        kind=kind,
        payload=payload,
        summary="Buy something",
        now=1.0,
    )


def signed(
    database: sqlite3.Connection, passkey: FakePasskey, made: Card, payload: dict[str, Any] | None
) -> PasskeyAssertion:
    """What the desktop sends after Touch ID: the engine's challenge, signed on this computer."""
    issued = spend_approval.challenge(
        database, made, payload or made.payload, device_id=passkey.device_id, now=NOW
    )
    signature = passkey.sign(base64.b64encode(issued.challenge).decode())
    return PasskeyAssertion(issued.id, base64.b64decode(signature))


@pytest.mark.parametrize(
    ("kind", "payload", "charge"),
    [
        (
            "finance.buy",
            RAMP_PURCHASE,
            Charge("SaaStr", "$399.00", "Ramp Agent Card (Software)"),
        ),
        ("credits.spend", APOLLO_EMAILS, Charge("Apollo", "40 credits", "Your Apollo credits")),
        (
            "credits.spend",
            SIGNALHIRE_LOOKUP,
            Charge("SignalHire", "Up to 2 credits", "Your SignalHire credits"),
        ),
        (
            "credits.spend",
            {**SIGNALHIRE_LOOKUP, "estimated_credits": 1.0},
            Charge("SignalHire", "Up to 1 credit", "Your SignalHire credits"),
        ),
        ("sales.quote", QUOTE, Charge("Atlas", "Up to $12.50", "Your Atlas balance")),
        ("finance.write", STRIPE_REFUND, Charge("Stripe", "$50.00", "Your Stripe account")),
        (
            "finance.write",
            STRIPE_PRICE_CHANGE,
            Charge("Stripe", "Not known", "Your Stripe account"),
        ),
        (
            "finance.write",
            {**STRIPE_PRICE_CHANGE, "action": "subscription_cancel"},
            Charge("Stripe", "Not known", "Your Stripe account"),
        ),
        (
            "tool.action",
            MCP_SPEND,
            Charge("Acme Billing", "Not known", "Your Acme Billing account"),
        ),
        ("browser.send", SITE_PAYS, Charge("Notion", "$96.00", "Not known")),
    ],
)
def test_every_card_that_spends_shows_its_shop_exact_amount_and_payment_method(
    kind: CardKind, payload: dict[str, Any], charge: Charge
) -> None:
    assert spend_approval.charge_of(kind, payload) == charge


@pytest.mark.parametrize(
    "kind", ["email.send", "finance.write", "app.launch", "instantly.send", "tool.action"]
)
def test_a_card_that_spends_nothing_needs_no_passkey(kind: CardKind) -> None:
    assert spend_approval.charge_of(kind, {}) is None


def test_a_finance_change_that_moves_no_money_needs_no_passkey() -> None:
    assert spend_approval.charge_of("finance.write", STRIPE_CUSTOMER) is None


@pytest.mark.parametrize(
    ("kind", "payload"), [("tool.action", MCP_CHANGE), ("browser.send", SITE_SENDS)]
)
def test_an_app_change_or_a_website_button_that_pays_nothing_needs_no_passkey(
    kind: CardKind, payload: dict[str, Any]
) -> None:
    assert spend_approval.charge_of(kind, payload) is None


@pytest.mark.parametrize(
    ("kind", "payload"), [("tool.action", MCP_SPEND), ("browser.send", SITE_PAYS)]
)
def test_a_spoken_approve_never_pays_an_app_or_a_website(
    database: sqlite3.Connection, mac: FakePasskey, kind: CardKind, payload: dict[str, Any]
) -> None:
    spends = card(database, kind, payload)

    with pytest.raises(NeedsAClick):
        approve(
            database,
            spends.id,
            {},
            now=NOW,
            by="spoken",
            passkey=signed(database, mac, spends, None),
        )

    assert _status(database, spends) == "pending"


@pytest.mark.parametrize(
    ("kind", "payload"), [("tool.action", MCP_SPEND), ("browser.send", SITE_PAYS)]
)
def test_a_pressed_approve_on_an_app_or_website_payment_needs_the_passkey(
    database: sqlite3.Connection, kind: CardKind, payload: dict[str, Any]
) -> None:
    spends = card(database, kind, payload)

    with pytest.raises(NeedsAPasskey):
        approve(database, spends.id, {}, now=NOW, by="pressed")

    assert _status(database, spends) == "pending"


def test_a_refund_is_refused_without_the_passkey_and_goes_with_it(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    refund = card(database, "finance.write", STRIPE_REFUND)

    with pytest.raises(NeedsAPasskey):
        approve(database, refund.id, {}, now=NOW, by="pressed")
    with pytest.raises(CardRefused):
        approve(database, refund.id, {}, now=NOW, by=None)
    assert _status(database, refund) == "pending"

    approved = approve(
        database, refund.id, {}, now=NOW, passkey=signed(database, mac, refund, None)
    )
    assert approved.status == "sending"


def test_approve_with_the_passkeys_signature_pays(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    purchase = card(database, "finance.buy", RAMP_PURCHASE)

    approved = approve(
        database, purchase.id, {}, now=NOW, passkey=signed(database, mac, purchase, None)
    )

    assert approved.status == "sending"


def test_the_challenge_names_the_card_its_revision_and_what_it_pays(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    purchase = card(database, "finance.buy", RAMP_PURCHASE)

    issued = spend_approval.challenge(
        database, purchase, purchase.payload, device_id=mac.device_id, now=NOW
    )

    said = json.loads(issued.challenge)
    assert {key: said[key] for key in ("card", "revision", "shop", "amount", "method")} == {
        "card": purchase.id,
        "revision": 1,
        "shop": "SaaStr",
        "amount": "$399.00",
        "method": "Ramp Agent Card (Software)",
    }
    assert issued.expires_at == NOW + spend_approval.CHALLENGE_LASTS


def test_approve_without_a_passkey_is_refused_and_pays_nothing(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    purchase = card(database, "finance.buy", RAMP_PURCHASE)

    with pytest.raises(NeedsAPasskey):
        approve(database, purchase.id, {}, now=NOW)

    assert _status(database, purchase) == "pending"


def test_a_spoken_approve_never_pays_even_with_a_signature(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    purchase = card(database, "finance.buy", RAMP_PURCHASE)

    with pytest.raises(NeedsAClick):
        approve(
            database,
            purchase.id,
            {},
            now=NOW,
            by="spoken",
            passkey=signed(database, mac, purchase, None),
        )

    assert _status(database, purchase) == "pending"


def test_a_scoped_run_never_pays_whatever_a_level_rule_or_review_allowed(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    """A scoped run (`by` None) is how an Always allow level or an allowed review carries a card
    out: on a card that spends, it is refused."""
    spend = card(database, "credits.spend", APOLLO_EMAILS)

    with pytest.raises(CardRefused):
        approve(database, spend.id, {}, now=NOW, by=None)

    assert _status(database, spend) == "pending"


def test_a_signature_from_a_key_that_isnt_the_registered_one_is_refused(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    purchase = card(database, "finance.buy", RAMP_PURCHASE)
    issued = spend_approval.challenge(
        database, purchase, purchase.payload, device_id=mac.device_id, now=NOW
    )
    forged = FakePasskey().sign(base64.b64encode(issued.challenge).decode())

    with pytest.raises(CardRefused):
        approve(
            database,
            purchase.id,
            {},
            now=NOW,
            passkey=PasskeyAssertion(issued.id, base64.b64decode(forged)),
        )

    assert _status(database, purchase) == "pending"


def test_a_signature_over_another_cards_challenge_is_refused(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    cheap = card(database, "finance.buy", {**RAMP_PURCHASE, "item": "Sticker"})
    dear = card(database, "finance.buy", RAMP_PURCHASE)

    with pytest.raises(CardRefused):
        approve(database, dear.id, {}, now=NOW, passkey=signed(database, mac, cheap, None))

    assert _status(database, dear) == "pending"


def test_a_signature_over_an_amount_the_card_no_longer_spends_is_refused(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    spend = card(database, "credits.spend", APOLLO_EMAILS)
    for_ten = signed(database, mac, spend, {**APOLLO_EMAILS, "estimated_credits": 10.0})

    with pytest.raises(CardRefused):
        approve(database, spend.id, {}, now=NOW, passkey=for_ten)

    assert _status(database, spend) == "pending"


def test_the_signed_amount_is_the_one_the_users_edit_makes(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    spend = card(database, "credits.spend", APOLLO_EMAILS)
    for_ten = signed(database, mac, spend, {**APOLLO_EMAILS, "estimated_credits": 10.0})

    approved = approve(database, spend.id, {"count": 10}, now=NOW, passkey=for_ten)

    assert (approved.status, approved.payload["estimated_credits"]) == ("sending", 10.0)


def test_a_challenge_that_ran_out_is_refused(
    database: sqlite3.Connection, mac: FakePasskey
) -> None:
    purchase = card(database, "finance.buy", RAMP_PURCHASE)
    assertion = signed(database, mac, purchase, None)

    with pytest.raises(CardRefused):
        approve(
            database,
            purchase.id,
            {},
            now=NOW + spend_approval.CHALLENGE_LASTS,
            passkey=assertion,
        )


def test_one_signature_approves_once(database: sqlite3.Connection, mac: FakePasskey) -> None:
    first = card(database, "finance.buy", RAMP_PURCHASE)
    assertion = signed(database, mac, first, None)
    approve(database, first.id, {}, now=NOW, passkey=assertion)

    assert passkeys.take(database, assertion.challenge_id, now=NOW) is None


def test_a_computer_with_no_passkey_gets_no_challenge(database: sqlite3.Connection) -> None:
    purchase = card(database, "finance.buy", RAMP_PURCHASE)

    with pytest.raises(spend_approval.NoPasskey):
        spend_approval.challenge(
            database, purchase, purchase.payload, device_id="device-new", now=NOW
        )


def test_a_windows_hello_signature_pays_too(database: sqlite3.Connection) -> None:
    windows = FakePasskey.windows_hello()
    passkeys.register(
        database, windows.device_id, base64.b64decode(windows.public_key), "rs256", now=1.0
    )
    purchase = card(database, "finance.buy", RAMP_PURCHASE)

    approved = approve(
        database, purchase.id, {}, now=NOW, passkey=signed(database, windows, purchase, None)
    )

    assert approved.status == "sending"


@pytest.mark.parametrize(
    ("public_key", "algorithm"),
    [
        (b"not a key", "es256"),
        (base64.b64decode(FakePasskey.windows_hello().public_key), "es256"),
        (base64.b64decode(FakePasskey().public_key), "rs256"),
    ],
    ids=["junk", "rsa-as-es256", "p256-as-rs256"],
)
def test_a_key_that_isnt_one_of_its_algorithm_is_never_registered(
    public_key: bytes, algorithm: str
) -> None:
    assert not spend_approval.fits(public_key, algorithm)


def _status(database: sqlite3.Connection, made: Card) -> str:
    current = find_card(database, made.id)
    assert current is not None
    return current.status
