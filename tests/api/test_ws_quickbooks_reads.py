"""Reading QuickBooks at once in chat: "has Acme paid?" answered from its invoices, customers found
by name, the company, items in the company's home currency, a payment, and the profit and loss and
aged receivables reports, every amount in Atlas's money; the actions listed are Atlas's own
QuickBooks catalogue, and an ask off it or to move money is refused before QuickBooks hears of it.
Requests keep within QuickBooks' limits for the company across runs, and a busy answer is waited
out for the minute QuickBooks asks."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.conftest import Waits
from tests.api.finance_chat import run_tool, switch_finance
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_quickbooks import Company, FakeQuickBooks, IntuitUser

type Json = dict[str, Any]

ESOTERIA = Company("9130350000000002", "Esoteria Inc", currency="CAD")
MAYA = IntuitUser("intuit-maya", "maya@esoteria.ai", "Maya", "Patel")
ACME: Json = {
    "Id": "58",
    "DisplayName": "Acme",
    "PrimaryEmailAddr": {"Address": "ap@acme.com"},
    "Active": True,
    "Balance": 1500.5,
}
PAID: Json = {
    "Id": "130",
    "DocNumber": "1037",
    "CustomerRef": {"value": "58", "name": "Acme"},
    "TxnDate": "2026-09-01",
    "DueDate": "2026-10-01",
    "TotalAmt": 2000,
    "Balance": 0,
    "EmailStatus": "EmailSent",
}
OPEN: Json = {**PAID, "Id": "131", "DocNumber": "1038", "TxnDate": "2026-10-01",
              "TotalAmt": 1500.5, "Balance": 1500.5}  # fmt: skip


@pytest.fixture(autouse=True)
def esoteria(rpc: Rpc, browser: TestClient, fake_quickbooks: FakeQuickBooks) -> FakeQuickBooks:
    """Esoteria's QuickBooks, connected by its admin, billing Acme in Canadian dollars."""
    switch_finance(quickbooks=True)
    fake_quickbooks.add_company(ESOTERIA)
    fake_quickbooks.add_user(MAYA, admin_of=ESOTERIA.realm)
    fake_quickbooks.add(ESOTERIA.realm, "Customer", dict(ACME))
    fake_quickbooks.add(ESOTERIA.realm, "Invoice", dict(PAID))
    fake_quickbooks.add(ESOTERIA.realm, "Invoice", dict(OPEN))
    url = rpc.call("connection.start", {"provider": "quickbooks"})["url"]
    browser.get("/oauth/callback", params=fake_quickbooks.returned(url, MAYA, ESOTERIA))
    return fake_quickbooks


def read(fake_openai: FakeOpenAI, rpc: Rpc, action: str, arguments: Json) -> Json:
    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {"app": "quickbooks", "action": action, "arguments": arguments},
    )
    return result


def asked(fake: FakeQuickBooks) -> Json:
    """The query of the last read QuickBooks was asked."""
    return fake.reads[-1].query


def test_has_acme_paid_is_read_from_its_unpaid_invoices_in_canadian_dollars(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    result = read(fake_openai, rpc, "invoices_list", {"customer_id": "58", "unpaid_only": True})

    [account] = result["accounts"]
    assert account["account"] == "maya@esoteria.ai (QuickBooks, Esoteria Inc)"
    [invoice] = account["response"]["Invoice"]
    assert invoice["DocNumber"] == "1038"
    assert invoice["Balance"] == {
        "amount_minor": 150050,
        "currency": "CAD",
        "display": "1,500.50 CAD",
    }
    assert asked(esoteria) == {
        "minorversion": "75",
        "query": "SELECT * FROM Invoice WHERE CustomerRef = '58' AND Balance > '0'"
        " ORDERBY TxnDate DESC MAXRESULTS 100",
    }
    assert esoteria.reads[-1].path == "/query"


def test_customers_are_found_by_name_with_a_quote_in_it_escaped(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    esoteria.add(ESOTERIA.realm, "Customer", {"DisplayName": "O'Brien Ltd", "Active": True})

    found = read(fake_openai, rpc, "customers_search", {"name": "o'brien"})
    acme = read(fake_openai, rpc, "customer_get", {"customer_id": "58"})

    [customer] = found["accounts"][0]["response"]["Customer"]
    assert customer["DisplayName"] == "O'Brien Ltd"
    assert esoteria.reads[-2].query["query"] == (
        "SELECT * FROM Customer WHERE Active = true AND DisplayName LIKE '%o\\'brien%'"
        " MAXRESULTS 100"
    )
    assert acme["accounts"][0]["response"]["Balance"]["display"] == "1,500.50 CAD"
    assert esoteria.reads[-1].path == "/customer/58"


def test_the_company_and_a_payment_are_read(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    esoteria.add(
        ESOTERIA.realm,
        "Payment",
        {"Id": "77", "TotalAmt": 2000, "Line": [{"Amount": 2000, "LinkedTxn": [{"TxnId": "130"}]}]},
    )

    company = read(fake_openai, rpc, "company", {})
    payment = read(fake_openai, rpc, "payment_get", {"payment_id": "77"})

    assert company["accounts"][0]["response"]["CompanyName"] == "Esoteria Inc"
    [line] = payment["accounts"][0]["response"]["Line"]
    assert line["Amount"]["display"] == "2,000.00 CAD"


def test_items_are_priced_in_the_companys_home_currency(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    esoteria.add(ESOTERIA.realm, "Item", {"Id": "5", "Name": "Onboarding", "UnitPrice": 150})

    result = read(fake_openai, rpc, "items_search", {"name": "onboard"})

    [item] = result["accounts"][0]["response"]["Item"]
    assert (item["Name"], item["UnitPrice"]["display"]) == ("Onboarding", "150.00 CAD")
    query, preferences = esoteria.reads[-2:]
    assert query.query["query"] == (
        "SELECT * FROM Item WHERE Active = true AND Name LIKE '%onboard%' MAXRESULTS 100"
    )
    assert preferences.path == "/preferences"


def test_the_profit_and_loss_report_has_its_money_columns_as_money(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    esoteria.set_report(
        ESOTERIA.realm,
        "ProfitAndLoss",
        {
            "Header": {"ReportName": "ProfitAndLoss", "Currency": "CAD"},
            "Columns": {
                "Column": [
                    {"ColTitle": "", "ColType": "Account"},
                    {"ColTitle": "Total", "ColType": "Money"},
                ]
            },
            "Rows": {
                "Row": [
                    {"ColData": [{"value": "Services"}, {"value": "12000.00"}]},
                    {"Summary": {"ColData": [{"value": "Net Income"}, {"value": "-250.75"}]}},
                ]
            },
        },  # fmt: skip
    )

    result = read(
        fake_openai,
        rpc,
        "report_profit_and_loss",
        {"start_date": "2026-01-01", "end_date": "2026-09-30", "customer_id": "58"},
    )

    services, net = result["accounts"][0]["response"]["Rows"]["Row"]
    assert services["ColData"][0] == {"value": "Services"}
    assert services["ColData"][1]["value"]["display"] == "12,000.00 CAD"
    assert net["Summary"]["ColData"][1]["value"]["display"] == "-250.75 CAD"
    assert (esoteria.reads[-1].path, esoteria.reads[-1].query) == (
        "/reports/ProfitAndLoss",
        {
            "minorversion": "75",
            "start_date": "2026-01-01",
            "end_date": "2026-09-30",
            "customer": "58",
        },
    )


def test_the_aged_receivables_report_is_read_as_of_a_day(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks
) -> None:
    read(fake_openai, rpc, "report_aged_receivables", {"report_date": "2026-10-12"})

    assert esoteria.reads[-1].path == "/reports/AgedReceivables"
    assert esoteria.reads[-1].query["report_date"] == "2026-10-12"


def test_finance_actions_lists_atlas_own_quickbooks_reads_and_changes(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    result, _ = run_tool(fake_openai, rpc, "ListFinanceActions", {"app": "quickbooks"})

    assert result["apps"] == [
        {
            "app": "quickbooks",
            "name": "QuickBooks",
            "accounts": ["maya@esoteria.ai (Esoteria Inc)"],
        }
    ]
    actions = {a["action"]: a["does"] for a in result["actions"]}
    assert [name for name, does in actions.items() if does == "read"] == [
        "company",
        "customers_search",
        "customer_get",
        "invoices_list",
        "invoice_get",
        "payment_get",
        "items_search",
        "report_profit_and_loss",
        "report_aged_receivables",
    ]
    assert [name for name, does in actions.items() if does == "change"] == [
        "customer_create",
        "invoice_create",
        "invoice_email",
    ]


@pytest.mark.parametrize(
    ("tool", "action", "refusal"),
    [
        (
            "ProposeFinanceChange",
            "payment_create",
            "Atlas never moves money between bank accounts, whatever the ask: do it in QuickBooks.",
        ),
        (
            "ProposeFinanceChange",
            "invoice_delete",
            "QuickBooks has no action invoice_delete, and Atlas never calls anything off its"
            " list. Find one with ListFinanceActions.",
        ),
        (
            "RunFinanceRead",
            "journal_entries_list",
            "QuickBooks has no action journal_entries_list, and Atlas never calls anything off"
            " its list. Find one with ListFinanceActions.",
        ),
    ],
)
def test_an_ask_off_atlas_quickbooks_list_or_to_move_money_is_refused_before_it_hears_of_it(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    esoteria: FakeQuickBooks,
    tool: str,
    action: str,
    refusal: str,
) -> None:
    before = len(esoteria.requests)

    result, step = run_tool(
        fake_openai, rpc, tool, {"app": "quickbooks", "action": action, "arguments": {}}
    )

    assert result["error"] == refusal
    assert step["ok"] is False
    assert len(esoteria.requests) == before


def test_reads_across_runs_keep_within_ten_requests_a_second_for_the_company(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks, waits: Waits
) -> None:
    # Each items search is two requests: the eleventh waits for the first to be a second old.
    for _ in range(6):
        read(fake_openai, rpc, "items_search", {})

    assert waits == [pytest.approx(1.0)]


def test_quickbooks_busy_is_waited_out_for_the_minute_it_asks(
    fake_openai: FakeOpenAI, rpc: Rpc, esoteria: FakeQuickBooks, waits: Waits
) -> None:
    esoteria.busy("GET", "/query")

    result = read(fake_openai, rpc, "company", {})

    assert result["accounts"][0]["response"]["CompanyName"] == "Esoteria Inc"
    assert waits == [60.0]
