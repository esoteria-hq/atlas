"""Finance's money picture (`finance.picture`): cash, what is owed to the user, what of it is
overdue and what was spent this month, read from the connected money apps when asked, each figure
in each currency on its own and never added across currencies. An app that doesn't answer leaves
its figures out and is named; nothing is kept, so each ask reads the apps again, and nothing reads
them before the user asks (docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import atlas
from atlas.integrations.finance_api import FinanceApi
from tests.api.finance_chat import connect, connect_brex, switch_finance
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_brex import BrexUser, FakeBrex
from tests.fakes.fake_finance_mcp import FinanceUser
from tests.fakes.fake_mercury import FakeMercury
from tests.fakes.fake_quickbooks import Company, FakeQuickBooks, IntuitUser
from tests.fakes.fake_stripe import FakeStripe, StripeAccount
from tests.fakes.fake_xero import FakeXero, Organisation, XeroUser

type Json = dict[str, Any]

ACME = StripeAccount("acct_acme", "billing@esoteria.ai", "Esoteria")
KEY = "rk_test_atlas"
BOOKS = Company("9130350000000002", "Esoteria Inc", currency="USD")
MAYA = IntuitUser("intuit-maya", "maya@example.com", "Maya", "Patel")
# 2026-09-30 and 2026-11-01, either side of the clock's 2026-10-09.
LAST_MONTH = 1_790_726_400
NEXT_MONTH = 1_793_491_200
MAYA_AT_MERCURY = FinanceUser("mu-maya", "maya@example.com", "Maya", "Patel", "org-eso", "Esoteria")
MAYA_AT_BREX = BrexUser("bu-maya", "maya@example.com", "Maya", "Patel")


def mercury_account(id: str, available: float) -> Json:
    """An account as Mercury's `GET /accounts` writes it: balances in whole dollars."""
    return {
        "id": id,
        "name": f"Mercury Checking {id}",
        "kind": "checking",
        "type": "mercury",
        "status": "active",
        "availableBalance": available,
        "currentBalance": available + 100,
    }


def brex_account(id: str, available: int, currency: str | None) -> Json:
    """A cash account as Brex's `GET /v2/accounts/cash` writes it: minor units with a currency."""
    return {
        "id": id,
        "name": f"Brex Business {id}",
        "status": "ACTIVE",
        "primary": id == "cash-1",
        "available_balance": {"amount": available, "currency": currency},
        "current_balance": {"amount": available + 500, "currency": currency},
    }


def connect_banks(
    rpc: Rpc, browser: TestClient, fake_mercury: FakeMercury, fake_brex: FakeBrex
) -> None:
    switch_finance(stripe=True, quickbooks=True, mercury=True, brex=True)
    connect(rpc, browser, fake_mercury, MAYA_AT_MERCURY)
    connect_brex(rpc, browser, fake_brex, MAYA_AT_BREX)


def stripe_invoice(id: str, currency: str, remaining: int, due: int, status: str = "open") -> Json:
    return {
        "id": id,
        "customer": "cus_acme",
        "status": status,
        "currency": currency,
        "amount_due": remaining,
        "amount_paid": 0,
        "amount_remaining": remaining,
        "due_date": due,
    }


def books_invoice(id: str, balance: float, due: str) -> Json:
    return {
        "Id": id,
        "DocNumber": id,
        "CustomerRef": {"value": "58", "name": "Acme"},
        "TxnDate": "2026-09-01",
        "DueDate": due,
        "TotalAmt": balance or 900,
        "Balance": balance,
    }


PROFIT_AND_LOSS: Json = {
    "Header": {"ReportName": "ProfitAndLoss", "Currency": "USD"},
    "Columns": {"Column": [{"ColTitle": "", "ColType": "Account"},
                           {"ColTitle": "Total", "ColType": "Money"}]},
    "Rows": {"Row": [
        {"group": "Income", "Summary": {"ColData": [{"value": "Total Income"},
                                                    {"value": "12000.00"}]}},
        {"group": "COGS", "Summary": {"ColData": [{"value": "Total Cost of Goods Sold"},
                                                  {"value": "1000.00"}]}},
        {"group": "Expenses", "Summary": {"ColData": [{"value": "Total Expenses"},
                                                      {"value": "3321.25"}]}},
        {"group": "NetIncome", "Summary": {"ColData": [{"value": "Net Income"},
                                                       {"value": "7678.75"}]}},
    ]},
}  # fmt: skip


@pytest.fixture(autouse=True)
def apps(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe, fake_quickbooks: FakeQuickBooks
) -> None:
    """Esoteria's Stripe, billing in dollars and yen, and its QuickBooks books in dollars."""
    switch_finance(stripe=True, quickbooks=True)
    fake_stripe.add_account(ACME)
    fake_stripe.add_key(KEY, ACME.id)
    fake_stripe.set_balance(
        ACME.id,
        {
            "available": [
                {"amount": 731250, "currency": "usd"},
                {"amount": 90000, "currency": "eur"},
            ],
            "pending": [{"amount": 5000, "currency": "usd"}],
        },
    )
    for invoice in (
        stripe_invoice("in_late", "usd", 500000, LAST_MONTH),
        stripe_invoice("in_yen", "jpy", 120000, NEXT_MONTH),
        stripe_invoice("in_paid", "usd", 0, LAST_MONTH, status="paid"),
    ):
        fake_stripe.add(ACME.id, "invoices", invoice)
    rpc.call("connection.add_key", {"connector": "stripe", "key": KEY, "settings": {}})

    fake_quickbooks.add_company(BOOKS)
    fake_quickbooks.add_user(MAYA, admin_of=BOOKS.realm)
    for invoice in (
        books_invoice("1037", 1500.5, "2026-10-01"),
        books_invoice("1038", 2000, "2026-10-20"),
        books_invoice("1039", 0, "2026-09-01"),
    ):
        fake_quickbooks.add(BOOKS.realm, "Invoice", invoice)
    fake_quickbooks.set_report(BOOKS.realm, "ProfitAndLoss", PROFIT_AND_LOSS)
    url = rpc.call("connection.start", {"provider": "quickbooks"})["url"]
    browser.get("/oauth/callback", params=fake_quickbooks.returned(url, MAYA, BOOKS))


def amounts(figure: Json) -> dict[str, int]:
    return {a["currency"]: a["amount_minor"] for a in figure["amounts"]}


def test_the_picture_reads_each_app_and_keeps_each_currency_apart(
    rpc: Rpc, clock: MovableClock, fake_stripe: FakeStripe, fake_quickbooks: FakeQuickBooks
) -> None:
    picture = rpc.call("finance.picture")

    assert amounts(picture["cash"]) == {"USD": 731250, "EUR": 90000}
    assert picture["cash"]["apps"] == ["Stripe"]
    assert amounts(picture["spent_this_month"]) == {"USD": 100000 + 332125}
    assert picture["spent_this_month"]["apps"] == ["QuickBooks"]
    assert picture["read_at"] == clock().timestamp()
    assert picture["failed"] == []
    [report] = [r for r in fake_quickbooks.reads if r.path.endswith("/ProfitAndLoss")]
    assert (report.query["start_date"], report.query["end_date"]) == ("2026-10-01", "2026-10-09")


def test_bank_balances_from_mercury_and_brex_join_cash_in_each_currency_naming_each_app(
    rpc: Rpc, browser: TestClient, fake_mercury: FakeMercury, fake_brex: FakeBrex
) -> None:
    connect_banks(rpc, browser, fake_mercury, fake_brex)
    fake_mercury.answer(
        "getAccounts",
        {"accounts": [mercury_account("m-1", 25000.5), mercury_account("m-2", 1000)]},
    )
    fake_brex.answer(
        "list_business_accounts",
        {
            "items": [brex_account("cash-1", 1200000, "USD"), brex_account("cash-2", 50000, "EUR")],
            "next_cursor": None,
        },
    )

    picture = rpc.call("finance.picture")

    assert picture["cash"]["amounts"] == [
        {
            "currency": "USD",
            "amount_minor": 731250 + 2500050 + 100000 + 1200000,
            "apps": ["Stripe", "Mercury", "Brex"],
        },
        {"currency": "EUR", "amount_minor": 90000 + 50000, "apps": ["Stripe", "Brex"]},
    ]
    assert picture["cash"]["apps"] == ["Stripe", "Mercury", "Brex"]
    assert picture["failed"] == []


def test_a_bank_answer_the_picture_cant_read_leaves_that_banks_cash_out_and_names_it(
    rpc: Rpc, browser: TestClient, fake_mercury: FakeMercury, fake_brex: FakeBrex
) -> None:
    connect_banks(rpc, browser, fake_mercury, fake_brex)
    fake_mercury.answer("getAccounts", {"accounts": [mercury_account("m-1", 25000.5)]})
    fake_brex.answer(
        "list_business_accounts",
        {
            "items": [brex_account("cash-1", 1200000, "USD"), brex_account("cash-2", 700, None)],
            "next_cursor": None,
        },
    )

    picture = rpc.call("finance.picture")

    assert picture["failed"] == ["Brex"], "an amount whose currency Brex didn't say"
    assert amounts(picture["cash"]) == {"USD": 731250 + 2500050, "EUR": 90000}
    assert picture["cash"]["apps"] == ["Stripe", "Mercury"]


def test_brex_refusing_a_user_who_isnt_an_admin_leaves_stripes_and_mercurys_cash(
    rpc: Rpc, browser: TestClient, fake_mercury: FakeMercury, fake_brex: FakeBrex
) -> None:
    connect_banks(rpc, browser, fake_mercury, fake_brex)
    fake_mercury.answer("getAccounts", {"accounts": [mercury_account("m-1", 25000.5)]})
    fake_brex.fail("list_business_accounts", "Only an account admin can see business accounts.")

    picture = rpc.call("finance.picture")

    assert picture["failed"] == ["Brex"]
    assert picture["cash"]["amounts"] == [
        {"currency": "USD", "amount_minor": 731250 + 2500050, "apps": ["Stripe", "Mercury"]},
        {"currency": "EUR", "amount_minor": 90000, "apps": ["Stripe"]},
    ]
    assert picture["cash"]["apps"] == ["Stripe", "Mercury"]


def test_brex_accounts_on_more_than_one_page_leave_brexs_cash_out_as_half_an_answer(
    rpc: Rpc, browser: TestClient, fake_mercury: FakeMercury, fake_brex: FakeBrex
) -> None:
    connect_banks(rpc, browser, fake_mercury, fake_brex)
    fake_mercury.answer("getAccounts", {"accounts": [mercury_account("m-1", 25000.5)]})
    fake_brex.answer(
        "list_business_accounts",
        {"items": [brex_account("cash-1", 1200000, "USD")], "next_cursor": "page-2"},
    )

    picture = rpc.call("finance.picture")

    assert picture["failed"] == ["Brex"], "accounts_list takes no cursor, so page two is unread"
    assert amounts(picture["cash"]) == {"USD": 731250 + 2500050, "EUR": 90000}


def test_with_books_connected_what_is_owed_and_overdue_is_the_books_alone(
    rpc: Rpc, fake_stripe: FakeStripe
) -> None:
    picture = rpc.call("finance.picture")

    assert amounts(picture["owed_to_you"]) == {"USD": 150050 + 200000}, (
        "a Stripe invoice synced into the books counts once, as the books say it"
    )
    assert picture["owed_to_you"]["apps"] == ["QuickBooks"]
    assert amounts(picture["overdue"]) == {"USD": 150050}
    assert picture["overdue"]["apps"] == ["QuickBooks"]
    assert [r for r in fake_stripe.requests if r.path == "/v1/invoices"] == []


def test_with_no_books_connected_stripes_open_invoices_are_owed_and_overdue(
    rpc: Rpc, fake_stripe: FakeStripe
) -> None:
    switch_finance(stripe=True, quickbooks=False)

    picture = rpc.call("finance.picture")

    assert amounts(picture["owed_to_you"]) == {"USD": 500000, "JPY": 120000}
    assert picture["owed_to_you"]["apps"] == ["Stripe"]
    assert amounts(picture["overdue"]) == {"USD": 500000}
    [listed] = [r for r in fake_stripe.requests if r.path == "/v1/invoices"]
    assert listed.params["status"] == "open"


def test_an_app_that_does_not_answer_leaves_its_figures_out_and_is_named(
    rpc: Rpc, fake_stripe: FakeStripe
) -> None:
    fake_stripe.down = True

    picture = rpc.call("finance.picture")

    assert picture["failed"] == ["Stripe"]
    assert picture["cash"] == {"amounts": [], "apps": []}
    assert amounts(picture["owed_to_you"]) == {"USD": 150050 + 200000}
    assert picture["owed_to_you"]["apps"] == ["QuickBooks"]
    assert amounts(picture["overdue"]) == {"USD": 150050}


def test_an_app_whose_read_breaks_any_other_way_is_named_and_the_rest_still_show(
    rpc: Rpc, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    call = FinanceApi.call

    async def breaks_on_stripe(self: FinanceApi, *args: Any, **kwargs: Any) -> Json:
        if self.provider == "stripe":
            raise RuntimeError("Stripe's client broke")
        return await call(self, *args, **kwargs)

    monkeypatch.setattr(FinanceApi, "call", breaks_on_stripe)

    picture = rpc.call("finance.picture")

    assert picture["failed"] == ["Stripe"]
    assert picture["cash"] == {"amounts": [], "apps": []}
    assert amounts(picture["owed_to_you"]) == {"USD": 150050 + 200000}
    assert "Stripe's client broke" in caplog.text


def test_an_app_refusing_one_read_leaves_all_of_its_figures_out(
    rpc: Rpc, fake_quickbooks: FakeQuickBooks
) -> None:
    fake_quickbooks.fail_on_its_side("GET", r".*/reports/ProfitAndLoss")

    picture = rpc.call("finance.picture")

    assert picture["failed"] == ["QuickBooks"]
    assert picture["spent_this_month"] == {"amounts": [], "apps": []}
    assert picture["owed_to_you"] == {"amounts": [], "apps": []}, (
        "Stripe's invoices never stand in for the books that didn't answer"
    )
    assert amounts(picture["cash"]) == {"USD": 731250, "EUR": 90000}


def test_nothing_owed_is_said_by_the_apps_that_answered(
    rpc: Rpc, fake_stripe: FakeStripe, fake_quickbooks: FakeQuickBooks
) -> None:
    fake_stripe.change(ACME.id, "invoices", "in_late", status="paid", amount_remaining=0)
    fake_stripe.change(ACME.id, "invoices", "in_yen", status="paid", amount_remaining=0)
    for invoice in ("1037", "1038"):
        fake_quickbooks.change(BOOKS.realm, "Invoice", invoice, Balance=0)

    picture = rpc.call("finance.picture")

    assert picture["overdue"] == {"amounts": [], "apps": ["QuickBooks"]}


def test_nothing_is_kept_so_each_ask_reads_the_apps_again_and_none_before(
    rpc: Rpc, fake_stripe: FakeStripe
) -> None:
    balance = [r for r in fake_stripe.requests if r.path == "/v1/balance"]
    assert balance == [], "the money apps were read before the user asked"

    rpc.call("finance.picture")
    rpc.call("finance.picture")

    assert len([r for r in fake_stripe.requests if r.path == "/v1/balance"]) == 2


def test_with_no_money_app_connected_the_picture_is_empty(rpc: Rpc) -> None:
    switch_finance(stripe=False, quickbooks=False)

    picture = rpc.call("finance.picture")

    empty: Json = {"amounts": [], "apps": []}
    assert [picture[f] for f in ("cash", "owed_to_you", "overdue", "spent_this_month")] == [
        empty
    ] * 4
    assert picture["failed"] == []


def test_xeros_unpaid_sales_invoices_are_owed_and_overdue_from_the_day_after_their_due_day(
    rpc: Rpc, browser: TestClient, fake_xero: FakeXero
) -> None:
    switch_finance(stripe=False, quickbooks=False, xero=True)
    books = Organisation("e5e5e5e5-0000-4000-8000-0000000e5o71", "Esoteria Ltd", currency="NZD")
    maya = XeroUser("xero-maya", "maya@example.com", "Maya", "Patel")
    fake_xero.add_organisation(books)
    fake_xero.add_user(maya, books.tenant_id)
    for number, due, owed in (("1", "2026-10-08", 1500.5), ("2", "2026-10-09", 300), ("3", "", 0)):
        fake_xero.add(books.tenant_id, "Invoices", {
            "InvoiceID": f"1a1a1a1a-0000-4000-8000-00000000000{number}",
            "Type": "ACCREC", "Status": "AUTHORISED" if owed else "PAID", "CurrencyCode": "AUD",
            "AmountDue": owed, "DueDateString": f"{due}T00:00:00" if due else None,
        })  # fmt: skip
    url = rpc.call("connection.start", {"provider": "xero"})["url"]
    browser.get("/oauth/callback", params=fake_xero.returned(url, maya, books))

    picture = rpc.call("finance.picture")

    assert amounts(picture["owed_to_you"]) == {"AUD": 150050 + 30000}
    assert amounts(picture["overdue"]) == {"AUD": 150050}
    assert picture["overdue"]["apps"] == ["Xero"]
    assert picture["failed"] == []


def test_each_amount_names_the_apps_that_gave_its_currency(
    rpc: Rpc, browser: TestClient, fake_xero: FakeXero
) -> None:
    switch_finance(stripe=True, quickbooks=True, xero=True)
    books = Organisation("e5e5e5e5-0000-4000-8000-0000000e5o72", "Esoteria Pty", currency="AUD")
    maya = XeroUser("xero-maya", "maya@example.com", "Maya", "Patel")
    fake_xero.add_organisation(books)
    fake_xero.add_user(maya, books.tenant_id)
    for number, currency, owed in (("1", "AUD", 1500.5), ("2", "USD", 300)):
        fake_xero.add(books.tenant_id, "Invoices", {
            "InvoiceID": f"1a1a1a1a-0000-4000-8000-00000000001{number}",
            "Type": "ACCREC", "Status": "AUTHORISED", "CurrencyCode": currency,
            "AmountDue": owed, "DueDateString": "2026-11-30T00:00:00",
        })  # fmt: skip
    url = rpc.call("connection.start", {"provider": "xero"})["url"]
    browser.get("/oauth/callback", params=fake_xero.returned(url, maya, books))

    picture = rpc.call("finance.picture")

    assert picture["owed_to_you"]["amounts"] == [
        {
            "currency": "USD",
            "amount_minor": 150050 + 200000 + 30000,
            "apps": ["QuickBooks", "Xero"],
        },
        {"currency": "AUD", "amount_minor": 150050, "apps": ["Xero"]},
    ]
    assert picture["owed_to_you"]["apps"] == ["QuickBooks", "Xero"]
    assert [a["apps"] for a in picture["cash"]["amounts"]] == [["Stripe"], ["Stripe"]]


def test_the_books_unpaid_invoices_are_read_page_after_page(
    rpc: Rpc, fake_quickbooks: FakeQuickBooks
) -> None:
    for number in range(250):
        fake_quickbooks.add(
            BOOKS.realm, "Invoice", books_invoice(f"2{number:03}", 10, "2026-11-30")
        )

    picture = rpc.call("finance.picture")

    assert amounts(picture["owed_to_you"]) == {"USD": 250 * 1000 + 150050 + 200000}
    assert picture["cut"] == []


def test_stripes_open_invoices_are_read_page_after_page(rpc: Rpc, fake_stripe: FakeStripe) -> None:
    switch_finance(stripe=True, quickbooks=False)
    for number in range(120):
        fake_stripe.add(
            ACME.id, "invoices", stripe_invoice(f"in_{number}", "usd", 1000, NEXT_MONTH)
        )

    picture = rpc.call("finance.picture")

    assert amounts(picture["owed_to_you"]) == {"USD": 500000 + 120 * 1000, "JPY": 120000}
    assert picture["cut"] == []


def test_xeros_unpaid_invoices_are_read_page_after_page(
    rpc: Rpc, browser: TestClient, fake_xero: FakeXero
) -> None:
    switch_finance(stripe=False, quickbooks=False, xero=True)
    books = Organisation("e5e5e5e5-0000-4000-8000-0000000e5o73", "Esoteria Ltd", currency="NZD")
    maya = XeroUser("xero-maya", "maya@example.com", "Maya", "Patel")
    fake_xero.add_organisation(books)
    fake_xero.add_user(maya, books.tenant_id)
    for number in range(130):
        fake_xero.add(books.tenant_id, "Invoices", {
            "InvoiceID": f"1a1a1a1a-0000-4000-8000-000000000{number:03}",
            "Type": "ACCREC", "Status": "AUTHORISED", "CurrencyCode": "NZD",
            "AmountDue": 10, "DueDateString": "2026-11-30T00:00:00",
        })  # fmt: skip
    url = rpc.call("connection.start", {"provider": "xero"})["url"]
    browser.get("/oauth/callback", params=fake_xero.returned(url, maya, books))

    picture = rpc.call("finance.picture")

    assert amounts(picture["owed_to_you"]) == {"NZD": 130 * 1000}
    assert picture["cut"] == []


def test_past_the_bound_the_picture_says_it_read_only_the_newest_invoices(
    rpc: Rpc, fake_quickbooks: FakeQuickBooks
) -> None:
    for number in range(1050):
        newer = {**books_invoice(f"3{number:04}", 10, "2026-11-30"), "TxnDate": "2026-10-05"}
        fake_quickbooks.add(BOOKS.realm, "Invoice", newer)

    picture = rpc.call("finance.picture")

    assert amounts(picture["owed_to_you"]) == {"USD": 1000 * 1000}
    assert picture["cut"] == ["QuickBooks"]
    assert picture["failed"] == []


def test_only_the_users_ask_reaches_the_picture_never_the_engines_own_work() -> None:
    root = Path(atlas.__file__).parent
    reaching = sorted(
        str(path.relative_to(root))
        for path in root.rglob("*.py")
        if re.search(r"atlas\.api\.finance_picture\b|from atlas\.api import .*\bfinance_picture\b",
                     path.read_text())
    )  # fmt: skip
    assert reaching == ["api/area_handlers.py"], (
        "only finance.picture's handler may read the money picture: no Round, routine, tick or"
        " other job of the engine's (ADR 2026-11-18)"
    )
