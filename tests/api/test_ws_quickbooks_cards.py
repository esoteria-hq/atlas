"""QuickBooks' changes on Finance cards, each proposed showing the record as QuickBooks reads it now
and made once on Approve after reading it again: a customer made, an invoice made with its item
lines, an invoice emailed. A record changed in QuickBooks since the card was made (its SyncToken
moved on) stops the card. Every POST carries a `requestid` made from the card's id, so a request
Atlas sends again (QuickBooks busy) is done once."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.finance_chat import switch_finance
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_quickbooks import Company, FakeQuickBooks, IntuitUser

type Json = dict[str, Any]

ESOTERIA = Company("9130350000000003", "Esoteria Inc")
MAYA = IntuitUser("intuit-maya", "maya@esoteria.ai", "Maya", "Patel")
ACME: Json = {
    "Id": "58",
    "DisplayName": "Acme",
    "PrimaryEmailAddr": {"Address": "ap@acme.com"},
    "Active": True,
    "Balance": 0,
}
OPEN: Json = {
    "Id": "131",
    "DocNumber": "1038",
    "CustomerRef": {"value": "58", "name": "Acme"},
    "TxnDate": "2026-10-01",
    "DueDate": "2026-10-31",
    "TotalAmt": 1500,
    "Balance": 1500,
    "EmailStatus": "NotSet",
    "BillEmail": {"Address": "ap@acme.com"},
}
ONBOARDING: Json = {"Id": "5", "Name": "Onboarding", "UnitPrice": 1250}
SUPPORT: Json = {"Id": "6", "Name": "Support", "UnitPrice": 250}
LINES: list[Json] = [
    {
        "item_id": "5",
        "description": "Onboarding",
        "unit_price": {"amount_minor": 125000, "currency": "USD"},
    },
    {
        "item_id": "6",
        "description": "Support hours",
        "quantity": 3,
        "unit_price": {"amount_minor": 25050, "currency": "USD"},
    },
]


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_quickbooks: FakeQuickBooks) -> FakeQuickBooks:
    """Esoteria's QuickBooks, connected by its admin, billing Acme."""
    switch_finance(quickbooks=True)
    fake_quickbooks.add_company(ESOTERIA)
    fake_quickbooks.add_user(MAYA, admin_of=ESOTERIA.realm)
    fake_quickbooks.add(ESOTERIA.realm, "Customer", dict(ACME))
    fake_quickbooks.add(ESOTERIA.realm, "Invoice", dict(OPEN))
    fake_quickbooks.add(ESOTERIA.realm, "Item", dict(ONBOARDING))
    fake_quickbooks.add(ESOTERIA.realm, "Item", dict(SUPPORT))
    url = rpc.call("connection.start", {"provider": "quickbooks"})["url"]
    browser.get("/oauth/callback", params=fake_quickbooks.returned(url, MAYA, ESOTERIA))
    return fake_quickbooks


def propose(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    """A chat run in which the model proposes one QuickBooks change: its card."""
    fake_openai.reply(
        ToolCall(
            "ProposeFinanceChange",
            {"app": "quickbooks", "action": action, "arguments": arguments},
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return card_of(rpc.submit(session_id, "Bill Acme for onboarding"))


def approved(rpc: Rpc, card: Json) -> Json:
    decide(rpc, card, "approve")
    return updates_until_settled(rpc)[-1]


def lines(card: Json) -> list[tuple[str, str]]:
    return [(line["label"], line["value"]) for line in card["finance"]["lines"]]


def test_a_new_customer_waits_on_a_card_then_is_made_once_with_the_cards_requestid(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "customer_create",
        {"name": "Northwind", "email": "ap@northwind.com", "company_name": "Northwind Traders"},
    )
    written_before = len(esoteria.writes)
    settled = approved(rpc, card)

    assert (card["kind"], card["status"], card["account"]) == (
        "finance.write",
        "pending",
        "maya@esoteria.ai (Esoteria Inc)",
    )
    assert written_before == 0
    assert card["summary"] == "Make the QuickBooks customer Northwind <ap@northwind.com>"
    assert lines(card) == [
        ("Name", "Northwind"),
        ("Email", "ap@northwind.com"),
        ("Company", "Northwind Traders"),
    ]
    assert card["finance"]["warnings"] == []
    [made] = esoteria.writes
    assert (made.path, made.body) == (
        "/customer",
        {
            "DisplayName": "Northwind",
            "CompanyName": "Northwind Traders",
            "PrimaryEmailAddr": {"Address": "ap@northwind.com"},
        },
    )
    assert made.query == {"minorversion": "75", "requestid": f"atlas-{card['id']}-1"}
    [northwind] = [
        c for c in esoteria.records(ESOTERIA.realm, "Customer") if c["DisplayName"] == "Northwind"
    ]
    assert settled["status"] == "sent"
    assert settled["finance"]["outcome"] == (
        f"QuickBooks made the customer Northwind (id {northwind['Id']})."
    )


def test_a_customer_whose_name_quickbooks_has_is_warned_of_and_refused_in_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    card = propose(fake_openai, rpc, "customer_create", {"name": "acme"})
    settled = approved(rpc, card)

    assert card["finance"]["warnings"] == [
        "QuickBooks already has a customer named acme (id 58): it won't make another of that name."
    ]
    assert (settled["status"], settled["problem"]) == (
        "failed",
        "QuickBooks refused (400): Duplicate Name Exists Error: The name supplied already exists."
        " : Id=58 Nothing was changed.",
    )


def test_an_invoice_is_made_with_its_item_lines_on_approve_and_not_emailed(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "invoice_create",
        {"customer_id": "58", "lines": LINES, "due_date": "2026-11-12"},
    )
    settled = approved(rpc, card)

    assert card["summary"] == "Make an invoice for Acme <ap@acme.com>"
    assert lines(card) == [
        ("Customer", "Acme <ap@acme.com>"),
        ("Line 1", "Onboarding: 1 × $1,250.00 = $1,250.00"),
        ("Line 2", "Support hours: 3 × $250.50 = $751.50"),
        ("Due", "2026-11-12"),
        ("Emailed", "Not yet: email it on its own card"),
    ]
    assert card["finance"]["money"] == {
        "amount_minor": 200150,
        "currency": "USD",
        "display": "$2,001.50",
    }
    [made] = esoteria.writes
    assert made.path == "/invoice"
    assert made.body == {
        "CustomerRef": {"value": "58"},
        "Line": [
            {
                "Amount": 1250.0,
                "DetailType": "SalesItemLineDetail",
                "Description": "Onboarding",
                "SalesItemLineDetail": {"ItemRef": {"value": "5"}, "Qty": 1, "UnitPrice": 1250.0},
            },
            {
                "Amount": 751.5,
                "DetailType": "SalesItemLineDetail",
                "Description": "Support hours",
                "SalesItemLineDetail": {"ItemRef": {"value": "6"}, "Qty": 3, "UnitPrice": 250.5},
            },
        ],
        "DueDate": "2026-11-12",
    }
    [invoice] = [i for i in esoteria.records(ESOTERIA.realm, "Invoice") if i["Id"] != OPEN["Id"]]
    assert (invoice["TotalAmt"], invoice["EmailStatus"]) == (2001.5, "NotSet")
    assert settled["finance"]["outcome"] == (
        f"QuickBooks made invoice {invoice['DocNumber']} for Acme, $2,001.50. Email it"
        " on its own card."
    )


def test_an_invoice_for_a_customer_changed_meanwhile_is_stopped(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    card = propose(fake_openai, rpc, "invoice_create", {"customer_id": "58", "lines": LINES})
    esoteria.change(ESOTERIA.realm, "Customer", "58", Active=False)

    settled = approved(rpc, card)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "In QuickBooks, it changed after the card was made, so nothing was changed. Ask Atlas"
        " for a new card.",
    )
    assert esoteria.writes == []


def test_emailing_an_invoice_waits_on_a_card_then_sends_it_once(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    card = propose(fake_openai, rpc, "invoice_email", {"invoice_id": "131"})
    settled = approved(rpc, card)

    assert card["summary"] == "Email invoice 1038 to Acme, $1,500.00"
    assert lines(card) == [
        ("Invoice", "1038"),
        ("Customer", "Acme"),
        ("Total", "$1,500.00"),
        ("Owed", "$1,500.00"),
        ("Due", "2026-10-31"),
        ("Emailed to", "ap@acme.com"),
    ]
    assert card["finance"]["warnings"] == []
    assert card["finance"]["money"]["display"] == "$1,500.00"
    reads = [r.path for r in esoteria.reads]
    assert reads[-2:] == ["/invoice/131", "/invoice/131"]
    [sent] = esoteria.writes
    assert (sent.path, sent.body, sent.content_type) == (
        "/invoice/131/send",
        None,
        "application/octet-stream",
    )
    assert sent.query == {"minorversion": "75", "requestid": f"atlas-{card['id']}-1"}
    assert esoteria.record(ESOTERIA.realm, "Invoice", "131")["EmailStatus"] == "EmailSent"
    assert settled["status"] == "sent"
    assert settled["finance"]["outcome"] == "QuickBooks emailed invoice 1038 to ap@acme.com."


def test_an_invoice_emailed_to_another_address_says_so_and_sends_it_there(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    card = propose(fake_openai, rpc, "invoice_email", {"invoice_id": "131", "to": "cfo@acme.com"})
    settled = approved(rpc, card)

    assert ("Emailed to", "cfo@acme.com") in lines(card)
    [sent] = esoteria.writes
    assert sent.query["sendTo"] == "cfo@acme.com"
    assert settled["finance"]["outcome"] == "QuickBooks emailed invoice 1038 to cfo@acme.com."


def test_a_stale_synctoken_stops_the_email_card_without_sending(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    card = propose(fake_openai, rpc, "invoice_email", {"invoice_id": "131"})
    esoteria.change(ESOTERIA.realm, "Invoice", "131", DueDate="2026-11-30")

    settled = approved(rpc, card)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "In QuickBooks, it changed after the card was made, so nothing was changed. Ask Atlas"
        " for a new card.",
    )
    assert esoteria.writes == []


def test_a_paid_or_already_emailed_invoice_is_warned_of(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    esoteria.change(ESOTERIA.realm, "Invoice", "131", Balance=0, EmailStatus="EmailSent")

    card = propose(fake_openai, rpc, "invoice_email", {"invoice_id": "131"})

    assert card["finance"]["warnings"] == [
        "QuickBooks says it's paid.",
        "QuickBooks emailed it before: this sends it again.",
    ]


def test_a_request_sent_again_after_quickbooks_was_busy_is_done_once(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    card = propose(fake_openai, rpc, "invoice_create", {"customer_id": "58", "lines": LINES})
    esoteria.busy("POST", "/invoice")

    settled = approved(rpc, card)

    made = esoteria.writes
    assert len(made) == 2
    assert {r.query["requestid"] for r in made} == {f"atlas-{card['id']}-1"}
    assert len(esoteria.records(ESOTERIA.realm, "Invoice")) == 2
    assert settled["status"] == "sent"


def test_quickbooks_failing_on_its_side_mid_change_ends_the_card_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    card = propose(fake_openai, rpc, "customer_create", {"name": "Northwind"})
    esoteria.fail_on_its_side("POST", "/customer")

    settled = approved(rpc, card)

    assert (settled["status"], settled["problem"]) == (
        "unknown",
        "Atlas can't tell whether QuickBooks made the change: check it in QuickBooks before"
        " asking again.",
    )
    assert [c["DisplayName"] for c in esoteria.records(ESOTERIA.realm, "Customer")] == [
        "Acme",
        "Northwind",
    ]
