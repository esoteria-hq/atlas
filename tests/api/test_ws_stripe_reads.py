"""Reading Stripe at once in chat: "has Acme paid?" answered from its invoices, amounts in each
currency's own decimals (a yen invoice has none), the balance, a charge's refunds; the actions
listed are Atlas's own Stripe catalogue, and an ask off it or to move money (a payout) is refused
before Stripe hears of it. Every read keeps within Stripe's limits."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import Waits
from tests.api.finance_chat import run_tool, switch_finance
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_stripe import FakeStripe, StripeAccount

type Json = dict[str, Any]

ACME = StripeAccount("acct_acme", "billing@esoteria.ai", "Esoteria")
KEY = "rk_test_atlas"
PAID: Json = {
    "id": "in_paid",
    "customer": "cus_acme",
    "customer_name": "Acme",
    "number": "ESO-0007",
    "status": "paid",
    "currency": "usd",
    "amount_due": 500000,
    "amount_paid": 500000,
    "amount_remaining": 0,
    "due_date": 1791000000,
    "hosted_invoice_url": "https://invoice.stripe.com/i/in_paid",
}
OPEN_YEN: Json = {
    **PAID,
    "id": "in_yen",
    "number": "ESO-0008",
    "status": "open",
    "currency": "jpy",
    "amount_due": 120000,
    "amount_paid": 0,
    "amount_remaining": 120000,
}


@pytest.fixture(autouse=True)
def acme(rpc: Rpc, fake_stripe: FakeStripe) -> FakeStripe:
    """Esoteria's Stripe, connected by a restricted key, billing Acme."""
    switch_finance(stripe=True)
    fake_stripe.add_account(ACME)
    fake_stripe.add_key(KEY, ACME.id)
    fake_stripe.add(
        ACME.id, "customers", {"id": "cus_acme", "name": "Acme", "email": "ap@acme.com"}
    )
    fake_stripe.add(ACME.id, "invoices", PAID)
    fake_stripe.add(ACME.id, "invoices", OPEN_YEN)
    rpc.call("connection.add_key", {"connector": "stripe", "key": KEY, "settings": {}})
    return fake_stripe


def read(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {"app": "stripe", "action": action, "arguments": arguments},
    )
    return result


def test_has_acme_paid_is_read_from_its_invoices_with_each_currencys_decimals(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeStripe
) -> None:
    result = read(fake_openai, rpc, "invoices_list", {"customer_id": "cus_acme"})

    [account] = result["accounts"]
    assert account["account"] == "billing@esoteria.ai (Stripe)"
    paid, yen = account["response"]["data"]
    assert (paid["number"], paid["status"]) == ("ESO-0007", "paid")
    assert paid["amount_paid"] == {
        "amount_minor": 500000,
        "currency": "USD",
        "display": "$5,000.00",
    }
    assert yen["amount_due"] == {"amount_minor": 120000, "currency": "JPY", "display": "¥120,000"}
    [asked] = [r for r in acme.requests if r.path == "/v1/invoices"]
    assert (asked.method, asked.params, asked.token) == ("GET", {"customer": "cus_acme"}, KEY)
    assert asked.version == "2026-09-30.endive"


def test_a_customer_is_found_by_name_through_stripes_search_and_by_email_exactly(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeStripe
) -> None:
    by_name = read(fake_openai, rpc, "customers_search", {"name": "acme"})
    by_email = read(fake_openai, rpc, "customers_search", {"email": "ap@acme.com"})

    assert [c["id"] for c in by_name["accounts"][0]["response"]["data"]] == ["cus_acme"]
    assert [c["id"] for c in by_email["accounts"][0]["response"]["data"]] == ["cus_acme"]
    search, listed = [r for r in acme.requests if r.path.startswith("/v1/customers")]
    assert (search.path, search.params) == ("/v1/customers/search", {"query": 'name~"acme"'})
    assert (listed.path, listed.params) == ("/v1/customers", {"email": "ap@acme.com"})


def test_the_balance_and_a_charges_refunds_are_read(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeStripe
) -> None:
    acme.set_balance(ACME.id, {"available": [{"amount": 731250, "currency": "usd"}]})
    acme.add(
        ACME.id, "refunds", {"id": "re_1", "charge": "ch_1", "amount": 2500, "currency": "cad"}
    )

    balance = read(fake_openai, rpc, "balance_get", {})
    refunds = read(fake_openai, rpc, "refunds_list", {"charge_id": "ch_1"})

    [available] = balance["accounts"][0]["response"]["available"]
    assert available["amount"]["display"] == "$7,312.50"
    [refund] = refunds["accounts"][0]["response"]["data"]
    assert refund["amount"]["display"] == "25.00 CAD"


def test_finance_actions_lists_atlas_own_stripe_reads_and_changes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result, _ = run_tool(fake_openai, rpc, "ListFinanceActions", {"app": "stripe"})

    assert result["apps"] == [
        {"app": "stripe", "name": "Stripe", "accounts": ["billing@esoteria.ai"]}
    ]
    actions = {a["action"]: a["does"] for a in result["actions"]}
    assert [name for name, does in actions.items() if does == "read"] == [
        "customers_search",
        "customer_get",
        "invoices_list",
        "invoice_get",
        "charges_list",
        "charge_get",
        "payment_intents_list",
        "subscriptions_list",
        "subscription_get",
        "payment_links_list",
        "refunds_list",
        "disputes_list",
        "balance_get",
        "products_list",
        "prices_list",
        "prices_get",
    ]
    assert [name for name, does in actions.items() if does == "change"] == [
        "customer_create",
        "invoice_create",
        "invoice_finalize",
        "invoice_send",
        "invoice_void",
        "payment_link_create",
        "refund",
        "subscription_cancel",
        "subscription_price_change",
    ]


@pytest.mark.parametrize(
    ("tool", "action", "refusal"),
    [
        (
            "ProposeFinanceChange",
            "payout_create",
            "Atlas never moves money between bank accounts, whatever the ask: do it in Stripe.",
        ),
        (
            "ProposeFinanceChange",
            "transfer_create",
            "Atlas never moves money between bank accounts, whatever the ask: do it in Stripe.",
        ),
        (
            "ProposeFinanceChange",
            "topup_create",
            "Stripe has no action topup_create, and Atlas never calls anything off its list. Find"
            " one with ListFinanceActions.",
        ),
        (
            "RunFinanceRead",
            "issuing_cards_list",
            "Stripe has no action issuing_cards_list, and Atlas never calls anything off its list."
            " Find one with ListFinanceActions.",
        ),
    ],
)
def test_an_ask_off_atlas_stripe_list_or_to_move_money_is_refused_before_stripe_hears_of_it(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeStripe, tool: str, action: str, refusal: str
) -> None:
    before = len(acme.requests)

    result, step = run_tool(
        fake_openai, rpc, tool, {"app": "stripe", "action": action, "arguments": {}}
    )

    assert result["error"] == refusal
    assert step["ok"] is False
    assert len(acme.requests) == before


def test_reads_keep_within_stripes_limit_of_25_requests_a_second(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, acme: FakeStripe, waits: Waits
) -> None:
    for number in range(30):
        acme.add(
            ACME.id, "prices", {"id": f"price_{number}", "unit_amount": 100, "currency": "usd"}
        )

    result = read(
        fake_openai, rpc, "prices_get", {"price_ids": [f"price_{number}" for number in range(30)]}
    )

    assert len(result["accounts"][0]["response"]["data"]) == 30
    assert waits == [pytest.approx(1.0)]
