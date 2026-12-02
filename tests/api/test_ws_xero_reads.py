"""Reading Xero at once in chat: "has Acme paid?" answered from its sales invoices, contacts found
by words with what they owe, the organisation, an invoice's payments, and the profit and loss and
aged receivables reports, every amount in Atlas's money (a record's own currency, else the
organisation's base currency); every request in the connection's organisation. The actions listed
are Atlas's own Xero catalogue, and an ask off it or to move money is refused before Xero hears of
it. Requests keep within Xero's 60 a minute for the organisation across runs; a busy answer is
waited out as long as Xero asks, and a spent daily allowance is not retried."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import Waits
from tests.api.finance_chat import run_tool, switch_finance
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_xero import FakeXero, Organisation, XeroUser

type Json = dict[str, Any]

ESOTERIA = Organisation("e5e5e5e5-0000-4000-8000-0000000e5o71", "Esoteria Ltd", currency="NZD")
MAYA = XeroUser("xero-maya", "maya@esoteria.ai", "Maya", "Patel")
ACME_ID = "a0a0a0a0-0000-4000-8000-00000000acme"
PAID_ID = "1a1a1a1a-0000-4000-8000-000000000001"
OPEN_ID = "1a1a1a1a-0000-4000-8000-000000000002"
ACME: Json = {
    "ContactID": ACME_ID,
    "Name": "Acme",
    "EmailAddress": "ap@acme.com",
    "ContactStatus": "ACTIVE",
    "Balances": {"AccountsReceivable": {"Outstanding": 1500.5, "Overdue": 0}},
}
PAID: Json = {
    "InvoiceID": PAID_ID,
    "InvoiceNumber": "INV-0037",
    "Type": "ACCREC",
    "Contact": {"ContactID": ACME_ID, "Name": "Acme"},
    "Status": "PAID",
    "CurrencyCode": "AUD",
    "Total": 2000,
    "AmountDue": 0,
    "AmountPaid": 2000,
}
OPEN: Json = {**PAID, "InvoiceID": OPEN_ID, "InvoiceNumber": "INV-0038", "Status": "AUTHORISED",
              "Total": 1500.5, "AmountDue": 1500.5, "AmountPaid": 0}  # fmt: skip
BILL: Json = {**OPEN, "InvoiceID": "1a1a1a1a-0000-4000-8000-000000000003", "Type": "ACCPAY"}


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_xero: FakeXero) -> FakeXero:
    """Esoteria's Xero, in New Zealand dollars, billing Acme in Australian dollars."""
    switch_finance(xero=True)
    fake_xero.add_organisation(ESOTERIA)
    fake_xero.add_user(MAYA, ESOTERIA.tenant_id)
    fake_xero.add(ESOTERIA.tenant_id, "Contacts", dict(ACME))
    for invoice in (PAID, OPEN, BILL):
        fake_xero.add(ESOTERIA.tenant_id, "Invoices", dict(invoice))
    url = rpc.call("connection.start", {"provider": "xero"})["url"]
    browser.get("/oauth/callback", params=fake_xero.returned(url, MAYA, ESOTERIA))
    return fake_xero


def read(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {"app": "xero", "action": action, "arguments": arguments},
    )
    return result


def test_has_acme_paid_is_read_from_its_open_sales_invoices_in_their_currency(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    result = read(
        fake_openai, rpc, "invoices_list", {"contact_id": ACME_ID, "statuses": ["AUTHORISED"]}
    )

    [account] = result["accounts"]
    assert account["account"] == "maya@esoteria.ai (Xero, Esoteria Ltd)"
    [invoice] = account["response"]["Invoices"]
    assert invoice["InvoiceNumber"] == "INV-0038"
    assert invoice["AmountDue"] == {
        "amount_minor": 150050,
        "currency": "AUD",
        "display": "1,500.50 AUD",
    }
    [asked] = esoteria.reads
    assert (asked.path, asked.tenant) == ("/Invoices", ESOTERIA.tenant_id)
    assert asked.query == {
        "where": 'Type=="ACCREC"',
        "ContactIDs": ACME_ID,
        "Statuses": "AUTHORISED",
        "order": "Date DESC",
        "page": "1",
    }


def test_contacts_are_found_by_words_with_what_they_owe_in_the_base_currency(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    found = read(fake_openai, rpc, "contacts_search", {"query": "acme"})
    one = read(fake_openai, rpc, "contact_get", {"contact_id": ACME_ID})

    [contact] = found["accounts"][0]["response"]["Contacts"]
    owed = contact["Balances"]["AccountsReceivable"]["Outstanding"]
    assert owed == {"amount_minor": 150050, "currency": "NZD", "display": "1,500.50 NZD"}
    assert one["accounts"][0]["response"]["Name"] == "Acme"
    assert [(r.path, r.query) for r in esoteria.reads] == [
        ("/Organisation", {}),
        ("/Contacts", {"searchTerm": "acme"}),
        ("/Organisation", {}),
        (f"/Contacts/{ACME_ID}", {}),
    ]


def test_the_organisation_is_read(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    result = read(fake_openai, rpc, "organisation", {})

    organisation = result["accounts"][0]["response"]
    assert (organisation["Name"], organisation["BaseCurrency"]) == ("Esoteria Ltd", "NZD")


def test_an_invoices_payments_are_read_in_its_currency(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    esoteria.add(
        ESOTERIA.tenant_id,
        "Payments",
        {"Amount": 2000, "Status": "AUTHORISED",
         "Invoice": {"InvoiceID": PAID_ID, "InvoiceNumber": "INV-0037", "CurrencyCode": "AUD"}},
    )  # fmt: skip

    result = read(fake_openai, rpc, "payments_list", {"invoice_id": PAID_ID})

    [payment] = result["accounts"][0]["response"]["Payments"]
    assert payment["Amount"]["display"] == "2,000.00 AUD"
    assert esoteria.reads[-1].query == {"where": f'Invoice.InvoiceID=guid("{PAID_ID}")'}


def test_payments_of_something_that_isnt_an_invoice_id_are_refused_before_xero_hears(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    before = len(esoteria.requests)

    result = read(fake_openai, rpc, "payments_list", {"invoice_id": '") OR (1=1'})

    assert result["problems"][0]["problem"] == "\") OR (1=1 isn't a Xero invoice id."
    assert len(esoteria.requests) == before


def test_the_profit_and_loss_report_has_its_amounts_in_the_base_currency(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    esoteria.set_report(
        ESOTERIA.tenant_id,
        "ProfitAndLoss",
        {"Reports": [{"ReportName": "Profit and Loss", "Rows": [
            {"RowType": "Header", "Cells": [{"Value": ""}, {"Value": "30 Sep 26"}]},
            {"RowType": "Section", "Title": "Income", "Rows": [
                {"RowType": "Row", "Cells": [{"Value": "Sales"}, {"Value": "12000.00"}]},
            ]},
            {"RowType": "Section", "Rows": [
                {"RowType": "SummaryRow", "Cells": [{"Value": "Net Profit"}, {"Value": "-250.75"}]},
            ]},
        ]}]},
    )  # fmt: skip

    result = read(
        fake_openai,
        rpc,
        "report_profit_and_loss",
        {"from_date": "2026-01-01", "to_date": "2026-09-30", "periods": 2, "timeframe": "QUARTER"},
    )

    header, income, net = result["accounts"][0]["response"]["Reports"][0]["Rows"]
    assert header["Cells"][1] == {"Value": "30 Sep 26"}
    [sales] = income["Rows"]
    assert sales["Cells"][0] == {"Value": "Sales"}
    assert sales["Cells"][1]["Value"]["display"] == "12,000.00 NZD"
    assert net["Rows"][0]["Cells"][1]["Value"]["display"] == "-250.75 NZD"
    assert (esoteria.reads[-1].path, esoteria.reads[-1].query) == (
        "/Reports/ProfitAndLoss",
        {"fromDate": "2026-01-01", "toDate": "2026-09-30", "periods": "2", "timeframe": "QUARTER"},
    )


def test_a_contacts_aged_receivables_are_read_as_of_a_day(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero
) -> None:
    read(fake_openai, rpc, "report_aged_receivables", {"contact_id": ACME_ID, "date": "2026-10-12"})

    assert (esoteria.reads[-1].path, esoteria.reads[-1].query) == (
        "/Reports/AgedReceivablesByContact",
        {"contactID": ACME_ID, "date": "2026-10-12"},
    )


def test_finance_actions_lists_atlas_own_xero_reads_and_changes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result, _ = run_tool(fake_openai, rpc, "ListFinanceActions", {"app": "xero"})

    assert result["apps"] == [
        {"app": "xero", "name": "Xero", "accounts": ["maya@esoteria.ai (Esoteria Ltd)"]}
    ]
    actions = {a["action"]: a["does"] for a in result["actions"]}
    assert [name for name, does in actions.items() if does == "read"] == [
        "organisation",
        "contacts_search",
        "contact_get",
        "invoices_list",
        "invoice_get",
        "payments_list",
        "report_profit_and_loss",
        "report_aged_receivables",
    ]
    assert [name for name, does in actions.items() if does == "change"] == [
        "contact_create",
        "invoice_create",
        "invoice_email",
    ]


@pytest.mark.parametrize(
    ("tool", "action", "refusal"),
    [
        (
            "ProposeFinanceChange",
            "bank_transfer_create",
            "Atlas never moves money between bank accounts, whatever the ask: do it in Xero.",
        ),
        (
            "ProposeFinanceChange",
            "invoice_void",
            "Xero has no action invoice_void, and Atlas never calls anything off its list. Find"
            " one with ListFinanceActions.",
        ),
        (
            "RunFinanceRead",
            "manual_journals_list",
            "Xero has no action manual_journals_list, and Atlas never calls anything off its"
            " list. Find one with ListFinanceActions.",
        ),
    ],
)
def test_an_ask_off_atlas_xero_list_or_to_move_money_is_refused_before_xero_hears_of_it(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero, tool: str, action: str, refusal: str
) -> None:
    before = len(esoteria.requests)

    result, step = run_tool(
        fake_openai, rpc, tool, {"app": "xero", "action": action, "arguments": {}}
    )

    assert result["error"] == refusal
    assert step["ok"] is False
    assert len(esoteria.requests) == before


def test_reads_across_runs_keep_within_sixty_requests_a_minute_for_the_organisation(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero, waits: Waits
) -> None:
    # Each contacts search is two requests: the sixty-first waits for the first to be a minute old.
    for _ in range(31):
        read(fake_openai, rpc, "contacts_search", {"query": "acme"})

    assert waits == [pytest.approx(60.0)]


def test_xero_busy_is_waited_out_as_long_as_it_asks(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero, waits: Waits
) -> None:
    esoteria.busy("GET", "/Organisation", retry_after="17")

    result = read(fake_openai, rpc, "organisation", {})

    assert result["accounts"][0]["response"]["Name"] == "Esoteria Ltd"
    assert waits == [17.0]


def test_too_many_requests_in_flight_at_once_is_tried_again_a_second_later(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero, waits: Waits
) -> None:
    esoteria.busy("GET", "/Organisation", problem="concurrent", retry_after=None)

    result = read(fake_openai, rpc, "organisation", {})

    assert "accounts" in result
    assert waits == [1.0]


def test_a_spent_daily_allowance_is_not_retried_and_says_when_it_resets(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeXero, waits: Waits
) -> None:
    esoteria.busy("GET", "/Organisation", problem="day", retry_after="18000")

    result = read(fake_openai, rpc, "organisation", {})

    assert result["problems"][0]["problem"] == (
        "Xero's daily allowance of requests for this organisation is used up. It resets in about"
        " 5 hours."
    )
    assert waits == []
    assert len(esoteria.reads) == 1
