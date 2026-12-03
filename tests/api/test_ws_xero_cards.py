"""Xero's changes on Finance cards, each proposed showing the record as Xero reads it now and made
once on Approve after reading it again: a contact made, a sales invoice made (a draft, or approved
so it can be emailed), an invoice emailed to its contact. A record changed in Xero since the card
was made (its UpdatedDateUTC moved on) stops the card. Every POST and PUT carries an
`Idempotency-Key` made from the card's id, so a request Atlas sends again (Xero busy) is done
once."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.finance_chat import switch_finance
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_xero import FakeXero, Organisation, XeroUser

type Json = dict[str, Any]

ESOTERIA = Organisation("e5e5e5e5-0000-4000-8000-0000000ca7d5", "Esoteria Ltd")
MAYA = XeroUser("xero-maya", "maya@example.com", "Maya", "Patel")
ACME_ID = "a0a0a0a0-0000-4000-8000-00000000acme"
OPEN_ID = "1a1a1a1a-0000-4000-8000-000000000038"
ACME: Json = {
    "ContactID": ACME_ID,
    "Name": "Acme",
    "EmailAddress": "ap@acme.com",
    "ContactStatus": "ACTIVE",
}
OPEN: Json = {
    "InvoiceID": OPEN_ID,
    "InvoiceNumber": "INV-0038",
    "Type": "ACCREC",
    "Contact": {"ContactID": ACME_ID, "Name": "Acme"},
    "Status": "AUTHORISED",
    "CurrencyCode": "USD",
    "DueDateString": "2026-10-31T00:00:00",
    "Total": 1500,
    "AmountDue": 1500,
    "AmountPaid": 0,
    "SentToContact": False,
}
LINES: list[Json] = [
    {
        "description": "Onboarding",
        "quantity": 1,
        "unit_amount": {"amount_minor": 125000, "currency": "USD"},
        "account_code": "200",
    },
    {
        "description": "Support hours",
        "quantity": 3,
        "unit_amount": {"amount_minor": 25050, "currency": "USD"},
        "account_code": "200",
    },
]


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_xero: FakeXero) -> FakeXero:
    """Esoteria's Xero, connected by Maya, billing Acme."""
    switch_finance(xero=True)
    fake_xero.add_organisation(ESOTERIA)
    fake_xero.add_user(MAYA, ESOTERIA.tenant_id)
    fake_xero.add(ESOTERIA.tenant_id, "Contacts", dict(ACME))
    fake_xero.add(ESOTERIA.tenant_id, "Invoices", dict(OPEN))
    url = rpc.call("connection.start", {"provider": "xero"})["url"]
    browser.get("/oauth/callback", params=fake_xero.returned(url, MAYA, ESOTERIA))
    return fake_xero


def propose(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    """A chat run in which the model proposes one Xero change: its card."""
    fake_openai.reply(
        ToolCall(
            "ProposeFinanceChange",
            {"app": "xero", "action": action, "arguments": arguments},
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


def test_a_new_contact_waits_on_a_card_then_is_made_once_with_the_cards_key(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "contact_create",
        {"name": "Northwind", "email": "ap@northwind.com", "phone": "+64 9 555 0100"},
    )
    written_before = len(esoteria.writes)
    settled = approved(rpc, card)

    assert (card["kind"], card["status"], card["account"]) == (
        "finance.write",
        "pending",
        "maya@example.com (Esoteria Ltd)",
    )
    assert written_before == 0
    assert card["summary"] == "Make the Xero contact Northwind <ap@northwind.com>"
    assert lines(card) == [
        ("Name", "Northwind"),
        ("Email", "ap@northwind.com"),
        ("Phone", "+64 9 555 0100"),
    ]
    assert card["finance"]["warnings"] == []
    [made] = esoteria.writes
    assert (made.method, made.path, made.tenant) == ("PUT", "/Contacts", ESOTERIA.tenant_id)
    assert made.body == {
        "Contacts": [
            {
                "Name": "Northwind",
                "EmailAddress": "ap@northwind.com",
                "Phones": [{"PhoneType": "DEFAULT", "PhoneNumber": "+64 9 555 0100"}],
            }
        ]
    }
    assert made.idempotency_key == f"atlas-{card['id']}-1"
    [northwind] = [
        c for c in esoteria.records(ESOTERIA.tenant_id, "Contacts") if c["Name"] == "Northwind"
    ]
    assert settled["status"] == "sent"
    assert settled["finance"]["outcome"] == (
        f"Xero made the contact Northwind (id {northwind['ContactID']})."
    )


def test_a_contact_whose_name_xero_has_is_warned_of_and_refused_in_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    card = propose(fake_openai, rpc, "contact_create", {"name": "acme"})
    settled = approved(rpc, card)

    assert card["finance"]["warnings"] == [
        "Xero already has a contact named acme: it won't make another of that name."
    ]
    assert (settled["status"], settled["problem"]) == (
        "failed",
        "Xero refused (400): The contact name acme is already assigned to another contact. The"
        " contact name must be unique across all active contacts. Nothing was changed.",
    )


def test_an_approved_invoice_is_made_with_its_lines_on_approve_and_not_emailed(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    card = propose(
        fake_openai,
        rpc,
        "invoice_create",
        {"contact_id": ACME_ID, "lines": LINES, "due_date": "2026-11-12", "approve": True},
    )
    settled = approved(rpc, card)

    assert card["summary"] == "Make an invoice for Acme <ap@acme.com>"
    assert lines(card) == [
        ("Contact", "Acme <ap@acme.com>"),
        ("Line 1", "Onboarding (account 200): 1 × $1,250.00 = $1,250.00"),
        ("Line 2", "Support hours (account 200): 3 × $250.50 = $751.50"),
        ("Due", "2026-11-12"),
        ("Status", "Approved, so it can be emailed"),
        ("Emailed", "Not yet: email it on its own card"),
    ]
    assert card["finance"]["money"] == {
        "amount_minor": 200150,
        "currency": "USD",
        "display": "$2,001.50",
    }
    assert card["finance"]["warnings"] == []
    [made] = esoteria.writes
    assert (made.method, made.path) == ("PUT", "/Invoices")
    assert made.body == {
        "Invoices": [
            {
                "Type": "ACCREC",
                "Contact": {"ContactID": ACME_ID},
                "LineItems": [
                    {"Description": "Onboarding", "Quantity": 1, "UnitAmount": 1250.0,
                     "AccountCode": "200"},
                    {"Description": "Support hours", "Quantity": 3, "UnitAmount": 250.5,
                     "AccountCode": "200"},
                ],
                "CurrencyCode": "USD",
                "DueDate": "2026-11-12",
                "Status": "AUTHORISED",
            }
        ]
    }  # fmt: skip
    [invoice] = [
        i for i in esoteria.records(ESOTERIA.tenant_id, "Invoices") if i["InvoiceID"] != OPEN_ID
    ]
    assert (invoice["Total"], invoice["SentToContact"]) == (2001.5, False)
    assert settled["finance"]["outcome"] == (
        f"Xero made invoice {invoice['InvoiceNumber']} for Acme, $2,001.50, approved: email it on"
        " its own card."
    )


def test_a_draft_invoice_needs_no_account_but_approving_one_without_is_warned_of(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    plain = [{k: v for k, v in line.items() if k != "account_code"} for line in LINES]

    draft = propose(fake_openai, rpc, "invoice_create", {"contact_id": ACME_ID, "lines": plain})
    approving = propose(
        fake_openai, rpc, "invoice_create", {"contact_id": ACME_ID, "lines": plain, "approve": True}
    )

    assert ("Status", "Draft") in lines(draft)
    assert draft["finance"]["warnings"] == []
    assert approving["finance"]["warnings"] == [
        "Xero approves an invoice only when every line names its sales account."
    ]


def test_an_invoice_for_a_contact_archived_meanwhile_is_stopped(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    card = propose(fake_openai, rpc, "invoice_create", {"contact_id": ACME_ID, "lines": LINES})
    esoteria.change(ESOTERIA.tenant_id, "Contacts", ACME_ID, ContactStatus="ARCHIVED")

    settled = approved(rpc, card)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "In Xero, it changed after the card was made, so nothing"
        " was changed. Ask Atlas for a new card.",
    )
    assert esoteria.writes == []


def test_emailing_an_invoice_waits_on_a_card_then_sends_it_once(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    card = propose(fake_openai, rpc, "invoice_email", {"invoice_id": OPEN_ID})
    settled = approved(rpc, card)

    assert card["summary"] == "Email invoice INV-0038 to Acme, $1,500.00"
    assert lines(card) == [
        ("Invoice", "INV-0038"),
        ("Contact", "Acme"),
        ("Total", "$1,500.00"),
        ("Owed", "$1,500.00"),
        ("Due", "2026-10-31"),
        ("Status", "AUTHORISED"),
        ("Emailed to", "ap@acme.com"),
    ]
    assert card["finance"]["warnings"] == []
    assert card["finance"]["money"]["display"] == "$1,500.00"
    [sent] = esoteria.writes
    assert (sent.method, sent.path, sent.body) == ("POST", f"/Invoices/{OPEN_ID}/Email", None)
    assert sent.idempotency_key == f"atlas-{card['id']}-2"
    assert esoteria.record(ESOTERIA.tenant_id, "Invoices", OPEN_ID)["SentToContact"] is True
    assert settled["status"] == "sent"
    assert settled["finance"]["outcome"] == "Xero emailed invoice INV-0038 to ap@acme.com."


def test_an_invoice_changed_in_xero_since_the_card_stops_the_email(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    card = propose(fake_openai, rpc, "invoice_email", {"invoice_id": OPEN_ID})
    esoteria.change(ESOTERIA.tenant_id, "Invoices", OPEN_ID, Status="PAID", AmountDue=0)

    settled = approved(rpc, card)

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "In Xero, it changed after the card was made, so nothing was changed. Ask Atlas for a"
        " new card.",
    )
    assert esoteria.writes == []


def test_a_draft_paid_or_already_sent_invoice_is_warned_of(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    esoteria.change(
        ESOTERIA.tenant_id, "Invoices", OPEN_ID, Status="DRAFT", AmountDue=0, SentToContact=True
    )

    card = propose(fake_openai, rpc, "invoice_email", {"invoice_id": OPEN_ID})

    assert card["finance"]["warnings"] == [
        "Xero emails only an approved invoice, and this one is DRAFT: approve it in Xero first.",
        "Xero says nothing is owed on it.",
        "Xero sent it before: this sends it again.",
    ]


def test_a_request_sent_again_after_xero_was_busy_carries_the_same_key_and_is_done_once(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    card = propose(fake_openai, rpc, "invoice_create", {"contact_id": ACME_ID, "lines": LINES})
    esoteria.busy("PUT", "/Invoices", retry_after="2")

    settled = approved(rpc, card)

    made = esoteria.writes
    assert len(made) == 2
    assert {r.idempotency_key for r in made} == {f"atlas-{card['id']}-1"}
    assert len(esoteria.records(ESOTERIA.tenant_id, "Invoices")) == 2
    assert settled["status"] == "sent"


def test_xero_failing_on_its_side_mid_change_ends_the_card_unknown(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    card = propose(fake_openai, rpc, "contact_create", {"name": "Northwind"})
    esoteria.fail_on_its_side("PUT", "/Contacts")

    settled = approved(rpc, card)

    assert (settled["status"], settled["problem"]) == (
        "unknown",
        "Atlas can't tell whether Xero made the change: check it in Xero before asking again.",
    )
    assert [c["Name"] for c in esoteria.records(ESOTERIA.tenant_id, "Contacts")] == [
        "Acme",
        "Northwind",
    ]
