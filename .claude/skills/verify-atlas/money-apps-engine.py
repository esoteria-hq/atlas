"""Disposable money apps for Finance's money picture: a scripted Stripe (a balance in dollars and
euros, open invoices, two of them late), a scripted QuickBooks (its company in dollars, unpaid
invoices, this month's profit and loss) and two scripted banks, Mercury (two accounts in dollars)
and Brex (a business account in dollars and one in euros), no live accounts and no model.
`fixture connect` connects all four as the user would (Stripe's restricted key, the others'
sign-ins); `fixture stripe-down` and
`fixture stripe-up` take Stripe away and bring it back, for an app that doesn't answer;
`fixture stripe-slow` has Stripe answer each request 8 s late (`stripe-up` ends it), so the
picture's placeholders stay long enough to be focused."""

import argparse
import asyncio
import logging
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from fixture_model import scripted_model  # beside this file, on the script's path

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.fakes.fake_brex import BrexUser, FakeBrex
from tests.fakes.fake_finance_mcp import FinanceUser
from tests.fakes.fake_mercury import FakeMercury
from tests.fakes.fake_quickbooks import Company, FakeQuickBooks, IntuitUser
from tests.fakes.fake_stripe import FakeStripe, StripeAccount

type Json = dict[str, Any]

STRIPE_ACCOUNT = StripeAccount("acct_esoteria", "billing@esoteria.ai", "Esoteria")
STRIPE_KEY = "rk_test_verify_money"
BOOKS = Company("9130350000000002", "Esoteria Inc", currency="USD")
MAYA = IntuitUser("intuit-maya", "maya@esoteria.ai", "Maya", "Patel")
MAYA_AT_MERCURY = FinanceUser("mu-maya", "maya@esoteria.ai", "Maya", "Patel", "org-eso", "Esoteria")
MAYA_AT_BREX = BrexUser("bu-maya", "maya@esoteria.ai", "Maya", "Patel")


def _now() -> datetime:
    return datetime.now(UTC)


class _SlowStripe(FakeStripe):
    """The pretend Stripe, answering `late` seconds after each request."""

    late = 0.0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(self.late)
        return await super().handle_async_request(request)


def _stripe(now: datetime) -> _SlowStripe:
    stripe = _SlowStripe(_now)
    stripe.add_account(STRIPE_ACCOUNT)
    stripe.add_key(STRIPE_KEY, STRIPE_ACCOUNT.id)
    stripe.set_balance(
        STRIPE_ACCOUNT.id,
        {"available": [{"amount": 41_230_000, "currency": "usd"},
                       {"amount": 900_000, "currency": "eur"}]},
    )  # fmt: skip
    for number, (currency, remaining, due_in) in enumerate(
        (("usd", 650_000, -9), ("usd", 325_000, -9), ("usd", 3_650_000, 6), ("eur", 420_000, 20))
    ):
        due = int((now + timedelta(days=due_in)).timestamp())
        stripe.add(STRIPE_ACCOUNT.id, "invoices", {
            "id": f"in_{number}", "customer": "cus_acme", "status": "open",
            "currency": currency, "amount_due": remaining, "amount_paid": 0,
            "amount_remaining": remaining, "due_date": due,
        })  # fmt: skip
    return stripe


def _quickbooks(now: datetime) -> FakeQuickBooks:
    books = FakeQuickBooks(_now)
    books.add_company(BOOKS)
    books.add_user(MAYA, admin_of=BOOKS.realm)
    for number, (balance, due_in) in enumerate(((4_800, -3), (12_000, 20))):
        books.add(BOOKS.realm, "Invoice", {
            "Id": str(200 + number), "DocNumber": str(1040 + number),
            "CustomerRef": {"value": "58", "name": "Brightline"},
            "TxnDate": (now - timedelta(days=30)).date().isoformat(),
            "DueDate": (now + timedelta(days=due_in)).date().isoformat(),
            "TotalAmt": balance, "Balance": balance,
        })  # fmt: skip
    books.set_report(BOOKS.realm, "ProfitAndLoss", {
        "Header": {"ReportName": "ProfitAndLoss", "Currency": "USD"},
        "Columns": {"Column": [{"ColTitle": "", "ColType": "Account"},
                               {"ColTitle": "Total", "ColType": "Money"}]},
        "Rows": {"Row": [
            {"group": "Income", "Summary": {"ColData": [{"value": "Total Income"},
                                                        {"value": "98000.00"}]}},
            {"group": "Expenses", "Summary": {"ColData": [{"value": "Total Expenses"},
                                                          {"value": "61940.00"}]}},
        ]},
    })  # fmt: skip
    return books


def _mercury() -> FakeMercury:
    """Mercury's accounts as its `GET /accounts` writes them: balances in whole dollars."""
    mercury = FakeMercury(_now)
    mercury.answer("getAccounts", {"accounts": [
        {"id": "m-ops", "name": "Mercury Checking", "kind": "checking", "type": "mercury",
         "status": "active", "availableBalance": 182_450.25, "currentBalance": 183_000.25},
        {"id": "m-save", "name": "Mercury Savings", "kind": "savings", "type": "mercury",
         "status": "active", "availableBalance": 60_000, "currentBalance": 60_000},
    ]})  # fmt: skip
    return mercury


def _brex() -> FakeBrex:
    """Brex's business accounts as its `GET /v2/accounts/cash` writes them: minor units."""
    brex = FakeBrex(_now)
    brex.answer("list_business_accounts", {"next_cursor": None, "items": [
        {"id": "cash-usd", "name": "Brex Business", "status": "ACTIVE", "primary": True,
         "available_balance": {"amount": 9_512_000, "currency": "USD"},
         "current_balance": {"amount": 9_600_000, "currency": "USD"}},
        {"id": "cash-eur", "name": "Brex Business EUR", "status": "ACTIVE", "primary": False,
         "available_balance": {"amount": 1_250_000, "currency": "EUR"},
         "current_balance": {"amount": 1_250_000, "currency": "EUR"}},
    ]})  # fmt: skip
    return brex


def app_factory() -> FastAPI:
    home = paths.atlas_home().resolve()
    if home.name != "home" or home.parent.parent != Path(__file__).resolve().parents[3] / ".verify":
        raise ValueError("This fixture requires a disposable verify-atlas profile.")
    paths.config_file().write_text(
        "finance:\n  providers:\n"
        + "".join(f"    {app}: on\n" for app in ("stripe", "quickbooks", "mercury", "brex"))
    )
    now = _now()
    stripe, books, mercury, brex = _stripe(now), _quickbooks(now), _mercury(), _brex()
    model = scripted_model()
    app = create_app(
        providers=Providers(
            stripe.provider(), books.provider(), mercury.provider(), brex.provider()
        ),
        openai=model.client(),
        learn_your_voice=False,
        run_briefs=False,
        own_work={"page_changes"},
    )

    @app.post("/verification/scenario")
    async def scenario(request: Request) -> JSONResponse:
        if request.headers.get("authorization") != "Bearer dev":
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        given: Json = await request.json()
        match given.get("scenario"):
            case "stripe-key":
                return JSONResponse({"key": STRIPE_KEY})
            case "quickbooks-return":
                return JSONResponse(books.returned(str(given["url"]), MAYA, BOOKS))
            case "mercury-return":
                return JSONResponse(mercury.returned(str(given["url"]), MAYA_AT_MERCURY))
            case "brex-return":
                return JSONResponse(brex.returned(str(given["url"]), MAYA_AT_BREX))
            case "stripe-down":
                stripe.down = True
            case "stripe-up":
                stripe.down, stripe.late = False, 0.0
            case "stripe-slow":
                stripe.late = 8.0
            case "reads":
                return JSONResponse(
                    {
                        "stripe": [r.path for r in stripe.requests if r.method == "GET"],
                        "quickbooks": [r.path for r in books.reads],
                        "mercury": [tool for tool, _, _ in mercury.tool_calls],
                        "brex": [tool for tool, _, _ in brex.tool_calls],
                    }
                )
            case other:
                return JSONResponse({"error": f"no scenario {other}"}, status_code=400)
        return JSONResponse({"done": given["scenario"]})

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    # Each read of the money picture, named in the engine's log, which otherwise shows warnings
    # alone: the proof that the apps are read only when Finance asks.
    picture = logging.getLogger("atlas.api.finance_picture")
    picture.setLevel(logging.INFO)
    shown = logging.StreamHandler()
    shown.setFormatter(logging.Formatter("%(asctime)s %(name)s: %(message)s"))
    picture.addHandler(shown)
    uvicorn.run(app_factory(), host="127.0.0.1", port=args.port, access_log=False)
