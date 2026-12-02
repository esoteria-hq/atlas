"""Stripe's changes on Finance cards, each proposed showing the record as Stripe reads it now and
made once on Approve after reading it again: a customer, an invoice made with its lines, finalized,
sent and voided, a payment link, a refund in part or whole, a subscription cancelled or moved to
another price. An invoice paid meanwhile isn't sent. Every POST carries an Idempotency-Key made
from the card's id, so a request Atlas sends again (Stripe busy mid-way) is done once. An
agent-tagged key held by Stripe's approval rules ends the card saying an admin approves it in
Stripe."""

from typing import Any

import pytest

from tests.api.finance_chat import switch_finance
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_stripe import FakeStripe, StripeAccount

type Json = dict[str, Any]

NOTHING: Json = {}
ESOTERIA = StripeAccount("acct_eso", "billing@esoteria.ai", "Esoteria")
KEY = "rk_test_atlas"
PRO: Json = {
    "id": "price_pro",
    "nickname": "Pro",
    "unit_amount": 9900,
    "currency": "usd",
    "active": True,
    "recurring": {"interval": "month"},
}
TEAM: Json = {**PRO, "id": "price_team", "nickname": "Team", "unit_amount": 19900}
OLD: Json = {**PRO, "id": "price_old", "nickname": "Legacy", "active": False}
CHARGE: Json = {
    "id": "ch_1",
    "amount": 120000,
    "amount_captured": 120000,
    "amount_refunded": 0,
    "refunded": False,
    "disputed": False,
    "currency": "usd",
    "customer": "cus_acme",
    "created": 1791000000,
    "status": "succeeded",
}
OPEN: Json = {
    "id": "in_open",
    "customer": "cus_acme",
    "customer_name": "Acme",
    "customer_email": "ap@acme.com",
    "number": "ESO-0009",
    "status": "open",
    "currency": "usd",
    "collection_method": "send_invoice",
    "amount_due": 150000,
    "amount_paid": 0,
    "amount_remaining": 150000,
    "due_date": 1792000000,
}
DRAFT: Json = {**OPEN, "id": "in_draft", "number": None, "status": "draft"}
SUBSCRIPTION: Json = {
    "id": "sub_1",
    "customer": "cus_acme",
    "status": "active",
    "cancel_at_period_end": False,
    "current_period_end": 1793000000,
    "items": {"object": "list", "data": [{"id": "si_1", "price": PRO, "quantity": 3}]},
}


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, fake_stripe: FakeStripe) -> FakeStripe:
    """Esoteria's Stripe, connected by a restricted agent-tagged key, billing Acme."""
    switch_finance(stripe=True)
    fake_stripe.add_account(ESOTERIA)
    fake_stripe.add_key(KEY, ESOTERIA.id)
    fake_stripe.add(
        ESOTERIA.id, "customers", {"id": "cus_acme", "name": "Acme", "email": "ap@acme.com"}
    )
    for price in (PRO, TEAM, OLD):
        fake_stripe.add(ESOTERIA.id, "prices", dict(price))
    fake_stripe.add(ESOTERIA.id, "charges", dict(CHARGE))
    fake_stripe.add(ESOTERIA.id, "invoices", dict(OPEN))
    fake_stripe.add(ESOTERIA.id, "invoices", {**DRAFT, "lines": {"data": []}})
    fake_stripe.add(ESOTERIA.id, "subscriptions", dict(SUBSCRIPTION))
    rpc.call("connection.add_key", {"connector": "stripe", "key": KEY, "settings": {}})
    return fake_stripe


def propose(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    """A chat run in which the model proposes one Stripe change: its card."""
    fake_openai.reply(
        ToolCall(
            "ProposeFinanceChange",
            {"app": "stripe", "action": action, "arguments": arguments},
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return card_of(rpc.submit(session_id, "Sort out Acme's billing"))


def approved(rpc: Rpc, card: Json) -> Json:
    """The card once Approve settled it."""
    decide(rpc, card, "approve")
    return updates_until_settled(rpc)[-1]


def lines(card: Json) -> list[tuple[str, str]]:
    return [(line["label"], line["value"]) for line in card["finance"]["lines"]]


def test_a_new_customer_waits_on_a_card_then_is_made_once_with_the_cards_key(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(
        fake_openai, rpc, "customer_create", {"name": "Northwind", "email": "ap@northwind.com"}
    )
    settled = approved(rpc, card)

    assert (card["kind"], card["status"], card["account"]) == (
        "finance.write",
        "pending",
        "billing@esoteria.ai",
    )
    assert card["summary"] == "Make the Stripe customer Northwind <ap@northwind.com>"
    assert lines(card) == [("Name", "Northwind"), ("Email", "ap@northwind.com")]
    assert card["finance"]["warnings"] == []
    [made] = esoteria.writes
    assert (made.method, made.path, made.params) == (
        "POST",
        "/v1/customers",
        {"name": "Northwind", "email": "ap@northwind.com"},
    )
    assert made.idempotency_key == f"atlas-{card['id']}-1"
    [northwind] = [
        c for c in esoteria.records(ESOTERIA.id, "customers") if c["name"] == "Northwind"
    ]
    assert settled["status"] == "sent"
    assert (
        settled["finance"]["outcome"] == f"Stripe made the customer Northwind ({northwind['id']})."
    )


def test_a_customer_whose_email_stripe_has_already_is_warned_of(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    card = propose(fake_openai, rpc, "customer_create", {"name": "Acme", "email": "ap@acme.com"})

    assert card["finance"]["warnings"] == [
        "Stripe already has a customer with this email: cus_acme."
    ]


def test_an_invoice_is_made_as_a_draft_with_its_lines_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "invoice_create",
        {
            "customer_id": "cus_acme",
            "lines": [
                {
                    "description": "Onboarding",
                    "amount": {"amount_minor": 250000, "currency": "USD"},
                },
                {"description": "Support", "amount": {"amount_minor": 50000, "currency": "USD"}},
            ],
            "days_until_due": 14,
        },
    )
    settled = approved(rpc, card)

    assert card["summary"] == "Make a draft invoice for Acme <ap@acme.com>"
    assert lines(card) == [
        ("Customer", "Acme <ap@acme.com>"),
        ("Line 1", "Onboarding: $2,500.00"),
        ("Line 2", "Support: $500.00"),
        ("Due", "14 days after it's sent"),
        ("It stays", "A draft: nothing is sent"),
    ]
    assert card["finance"]["money"] == {
        "amount_minor": 300000,
        "currency": "USD",
        "display": "$3,000.00",
    }
    made, lined = esoteria.writes
    assert (made.path, made.params) == (
        "/v1/invoices",
        {
            "customer": "cus_acme",
            "collection_method": "send_invoice",
            "auto_advance": "false",
            "days_until_due": "14",
            "currency": "usd",
        },
    )
    invoice_id = lined.path.split("/")[3]
    assert (lined.path, lined.params) == (
        f"/v1/invoices/{invoice_id}/add_lines",
        {
            "lines[0][description]": "Onboarding",
            "lines[0][amount]": "250000",
            "lines[1][description]": "Support",
            "lines[1][amount]": "50000",
        },
    )
    assert (made.idempotency_key, lined.idempotency_key) == (
        f"atlas-{card['id']}-1",
        f"atlas-{card['id']}-2",
    )
    invoice = esoteria.record(ESOTERIA.id, "invoices", invoice_id)
    assert (invoice["status"], invoice["total"]) == ("draft", 300000)
    assert settled["finance"]["outcome"] == (
        f"Stripe made draft invoice {invoice_id} for $3,000.00. Finalize it, then send it."
    )


def test_a_draft_invoice_is_finalized_and_its_pay_page_said(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(fake_openai, rpc, "invoice_finalize", {"invoice_id": "in_draft"})
    settled = approved(rpc, card)

    assert card["summary"] == "Finalize invoice in_draft to Acme, $1,500.00"
    assert card["finance"]["warnings"] == []
    assert esoteria.record(ESOTERIA.id, "invoices", "in_draft")["status"] == "open"
    assert settled["finance"]["outcome"].startswith("Stripe finalized invoice ACME-")
    assert settled["finance"]["outcome"].endswith(
        "Its pay page: https://invoice.stripe.com/i/in_draft"
    )


def test_sending_an_open_invoice_waits_on_a_card_then_emails_it_once(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(fake_openai, rpc, "invoice_send", {"invoice_id": "in_open"})
    sent_before = len(esoteria.writes)
    settled = approved(rpc, card)

    assert sent_before == 0
    assert card["summary"] == "Send invoice ESO-0009 to Acme, $1,500.00"
    assert lines(card) == [
        ("Invoice", "ESO-0009"),
        ("Customer", "Acme"),
        ("Amount due", "$1,500.00"),
        ("Paid", "$0.00"),
        ("Status", "open"),
        ("Due", "2026-10-14"),
        ("Emailed to", "ap@acme.com"),
    ]
    assert card["finance"]["money"]["display"] == "$1,500.00"
    reads = [r.path for r in esoteria.requests if r.method == "GET"]
    assert reads[-2:] == ["/v1/invoices/in_open", "/v1/invoices/in_open"]
    [sent] = esoteria.writes
    assert (sent.method, sent.path, sent.params) == ("POST", "/v1/invoices/in_open/send", {})
    assert settled["status"] == "sent"
    assert settled["finance"]["outcome"] == "Stripe sent invoice ESO-0009 to ap@acme.com."


def test_an_invoice_paid_meanwhile_stops_its_send_card(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(fake_openai, rpc, "invoice_send", {"invoice_id": "in_open"})
    esoteria.change(ESOTERIA.id, "invoices", "in_open", status="paid", amount_paid=150000)

    settled = approved(rpc, card)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "In Stripe, its status changed after the card was made, so nothing was changed. Ask"
        " Atlas for a new card.",
    )
    assert esoteria.writes == []


def test_a_draft_proposed_for_sending_is_warned_of(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    card = propose(fake_openai, rpc, "invoice_send", {"invoice_id": "in_draft"})

    assert card["finance"]["warnings"] == [
        "It's still a draft: finalize it before Stripe can send it."
    ]


def test_an_open_invoice_is_voided_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(fake_openai, rpc, "invoice_void", {"invoice_id": "in_open"})
    settled = approved(rpc, card)

    assert ("Voiding", "Can't be undone") in lines(card)
    assert esoteria.record(ESOTERIA.id, "invoices", "in_open")["status"] == "void"
    assert settled["finance"]["outcome"] == "Stripe voided invoice ESO-0009."


def test_a_payment_link_is_made_and_its_address_given(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "payment_link_create",
        {
            "lines": [
                {"price_id": "price_pro", "quantity": 2},
                {"name": "Setup", "amount": {"amount_minor": 5000, "currency": "USD"}},
            ]
        },
    )
    settled = approved(rpc, card)

    assert card["summary"] == "Make a payment link for Pro × 2, Setup"
    assert lines(card) == [("Line 1", "Pro: $99.00 × 2"), ("Line 2", "Setup: $50.00 × 1")]
    assert card["finance"]["money"]["display"] == "$248.00"
    [made] = esoteria.writes
    assert made.params == {
        "line_items[0][price]": "price_pro",
        "line_items[0][quantity]": "2",
        "line_items[1][price_data][currency]": "usd",
        "line_items[1][price_data][unit_amount]": "5000",
        "line_items[1][price_data][product_data][name]": "Setup",
        "line_items[1][quantity]": "1",
    }
    [link] = esoteria.records(ESOTERIA.id, "payment_links")
    assert settled["finance"]["outcome"] == f"Stripe made the payment link: {link['url']}"


def test_a_payment_link_on_an_archived_price_is_warned_of(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    card = propose(fake_openai, rpc, "payment_link_create", {"lines": [{"price_id": "price_old"}]})

    assert card["finance"]["warnings"] == ["Stripe says the price price_old isn't active."]


def test_part_of_a_charge_is_refunded_once_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "refund",
        {
            "charge_id": "ch_1",
            "amount": {"amount_minor": 20000, "currency": "USD"},
            "reason": "duplicate",
        },
    )
    settled = approved(rpc, card)

    assert card["summary"] == "Refund $200.00 of charge ch_1"
    assert lines(card) == [
        ("Charge", "$1,200.00 on 2026-10-03"),
        ("Customer", "cus_acme"),
        ("Refunded so far", "$0.00"),
        ("Refund", "$200.00"),
        ("Reason", "duplicate"),
    ]
    assert card["finance"]["money"]["display"] == "$200.00"
    [refund] = esoteria.writes
    assert (refund.path, refund.params) == (
        "/v1/refunds",
        {"charge": "ch_1", "amount": "20000", "reason": "duplicate"},
    )
    assert esoteria.record(ESOTERIA.id, "charges", "ch_1")["amount_refunded"] == 20000
    assert settled["finance"]["outcome"] == "Stripe refunded $200.00: succeeded."


def test_a_whole_refund_takes_what_is_left_and_a_refund_meanwhile_stops_it(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(fake_openai, rpc, "refund", {"charge_id": "ch_1"})
    esoteria.change(ESOTERIA.id, "charges", "ch_1", amount_refunded=20000)

    settled = approved(rpc, card)

    assert ("Refund", "$1,200.00, the rest of it") in lines(card)
    assert settled["status"] == "failed"
    assert "it changed after the card was made" in settled["problem"]
    assert esoteria.writes == []


def test_a_refund_in_another_currency_than_the_charge_is_refused_and_makes_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    fake_openai.reply(
        ToolCall(
            "finance_change",
            {
                "app": "stripe",
                "action": "refund",
                "arguments": {
                    "charge_id": "ch_1",
                    "amount": {"amount_minor": 5000, "currency": "JPY"},
                },
            },
            call_id="call-1",
        )
    )
    fake_openai.reply("I couldn't make that refund.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Refund Acme ¥5,000")

    said = [str(item.get("output", "")) for item in conversation(fake_openai.requests[-1])]
    assert any("The charge was in USD, not JPY" in each for each in said)
    assert rpc.call("approval.list")["cards"] == []
    assert esoteria.writes == []


def test_a_refund_over_what_is_left_is_warned_of(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    card = propose(
        fake_openai,
        rpc,
        "refund",
        {"charge_id": "ch_1", "amount": {"amount_minor": 130000, "currency": "USD"}},
    )

    assert card["finance"]["warnings"] == ["Only $1,200.00 of it is left to refund."]


@pytest.mark.parametrize(
    ("when", "cancel", "sent", "outcome"),
    [
        (
            "period_end",
            "At the end of its period, 2026-10-26",
            ("POST", {"cancel_at_period_end": "true"}),
            "Stripe will cancel the subscription at the end of its period, 2026-10-26.",
        ),
        ("now", "Now", ("DELETE", NOTHING), "Stripe cancelled the subscription."),
    ],
)
def test_a_subscription_is_cancelled_now_or_at_its_periods_end(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    esoteria: FakeStripe,
    when: str,
    cancel: str,
    sent: tuple[str, Json],
    outcome: str,
) -> None:
    card = propose(
        fake_openai, rpc, "subscription_cancel", {"subscription_id": "sub_1", "when": when}
    )
    settled = approved(rpc, card)

    assert card["summary"] == "Cancel subscription sub_1 for cus_acme"
    assert lines(card) == [
        ("Customer", "cus_acme"),
        ("Status", "active"),
        ("Item si_1", "Pro, $99.00 a month × 3"),
        ("Period ends", "2026-10-26"),
        ("Cancel", cancel),
    ]
    [made] = esoteria.writes
    assert (made.method, made.path, made.params) == (
        sent[0],
        "/v1/subscriptions/sub_1",
        sent[1],
    )
    assert settled["finance"]["outcome"] == outcome


def test_a_subscription_moves_to_another_price_keeping_its_quantity(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "subscription_price_change",
        {"subscription_id": "sub_1", "item_id": "si_1", "price_id": "price_team"},
    )
    settled = approved(rpc, card)

    assert card["summary"] == "Change the price of subscription sub_1 for cus_acme"
    assert lines(card)[-3:] == [
        ("Item", "si_1"),
        ("New price", "price_team"),
        ("Quantity", "3, kept"),
    ]
    [moved] = esoteria.writes
    assert (moved.path, moved.params) == (
        "/v1/subscriptions/sub_1",
        {"items[0][id]": "si_1", "items[0][price]": "price_team", "items[0][quantity]": "3"},
    )
    [item] = esoteria.record(ESOTERIA.id, "subscriptions", "sub_1")["items"]["data"]
    assert (item["price"]["id"], item["quantity"]) == ("price_team", 3)
    assert settled["finance"]["outcome"] == (
        "Stripe moved the subscription's item to the price price_team."
    )


def test_a_request_sent_again_after_stripe_was_busy_is_done_once(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "invoice_create",
        {
            "customer_id": "cus_acme",
            "lines": [
                {"description": "Onboarding", "amount": {"amount_minor": 1000, "currency": "USD"}}
            ],
        },
    )
    esoteria.busy("POST", r"/v1/invoices/[^/]+/add_lines")

    settled = approved(rpc, card)

    made = [r for r in esoteria.writes if r.path == "/v1/invoices"]
    assert len(made) == 2
    assert {r.idempotency_key for r in made} == {f"atlas-{card['id']}-1"}
    drafts = [
        i
        for i in esoteria.records(ESOTERIA.id, "invoices")
        if i["id"] not in ("in_open", "in_draft")
    ]
    assert len(drafts) == 1
    assert len(drafts[0]["lines"]["data"]) == 1
    assert settled["status"] == "sent"


def test_a_refund_stripes_approval_rules_hold_ends_saying_an_admin_approves_it_in_stripe(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    esoteria.needs_approval("POST", "/v1/refunds")
    card = propose(fake_openai, rpc, "refund", {"charge_id": "ch_1"})

    settled = approved(rpc, card)

    assert settled["status"] == "sent"
    assert settled["finance"]["outcome"] == (
        "Stripe is holding this for one of your Stripe admins to approve, as your account's"
        " approval rules ask for this key. It's made once an admin approves it in Stripe, within"
        " 14 days; nothing more to do in Atlas."
    )
    assert len(esoteria.approval_requests) == 1
    assert esoteria.record(ESOTERIA.id, "charges", "ch_1")["amount_refunded"] == 0


def test_stripe_failing_on_its_side_mid_change_ends_the_card_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeStripe
) -> None:
    esoteria.fail_on_its_side("POST", "/v1/refunds")
    card = propose(fake_openai, rpc, "refund", {"charge_id": "ch_1"})

    settled = approved(rpc, card)

    assert (settled["status"], settled["problem"]) == (
        "unknown",
        "Atlas can't tell whether Stripe made the change: check it in Stripe before asking again.",
    )
