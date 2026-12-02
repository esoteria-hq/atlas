"""Mercury and Expensify, read-only: each connects through its MCP server as the rep (Mercury
asked for its read scope alone), sits on the Finance shelf with nothing it may change, and answers
reads from chat; `ProposeFinanceChange` on either is refused in plain words before any request, and
an ask to move money is told Atlas never moves money between bank accounts."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.finance_chat import connect, query, run_tool
from tests.api.rpc import Rpc
from tests.fakes.fake_expensify import FakeExpensify
from tests.fakes.fake_finance_mcp import FakeFinanceMcp, FinanceUser
from tests.fakes.fake_mercury import FakeMercury
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

PRIYA_AT_ACME = FinanceUser("mu-priya", "priya@acme.com", "Priya", "Rao", "org-acme", "Acme Corp")
PRIYA = FinanceUser("eu-priya", "priya@acme.com", "Priya", "Rao")
WIRE: Json = {
    "id": "tx-1",
    "amount": 25000.5,
    "counterpartyName": "Acme Industries",
    "kind": "incomingDomesticWire",
    "status": "sent",
    "postedAt": "2026-10-08T14:00:00Z",
}


def scopes_asked(rpc: Rpc, fake: FakeFinanceMcp) -> tuple[set[str], set[str]]:
    """The scopes the profile registered with, and those the sign-in page was asked for."""
    url = rpc.call("connection.start", {"provider": fake.app().provider})["url"]
    [registration] = fake.registrations
    return set(registration.body.get("scope", "").split()), set(query(url).get("scope", "").split())


def test_connecting_mercury_asks_only_to_read_and_names_the_company(
    rpc: Rpc, browser: TestClient, fake_mercury: FakeMercury
) -> None:
    registered, asked = scopes_asked(rpc, fake_mercury)
    page = connect(rpc, browser, fake_mercury, PRIYA_AT_ACME)

    assert registered == asked == {"read", "offline_access"}
    assert "Acme Corp in Mercury is connected. You can go back to Atlas." in page
    assert [(tool, arguments) for tool, arguments, _ in fake_mercury.tool_calls] == [
        ("getOrganization", {})
    ]
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "mercury",
        "",
        "Acme Corp",
    )


def test_connecting_expensify_asks_for_its_tools_and_is_the_reps_one_account(
    rpc: Rpc, browser: TestClient, fake_expensify: FakeExpensify
) -> None:
    registered, asked = scopes_asked(rpc, fake_expensify)
    page = connect(rpc, browser, fake_expensify, PRIYA)
    connect(rpc, browser, fake_expensify, PRIYA)

    assert registered == asked == {"mcp:tools"}
    assert "Your account in Expensify is connected. You can go back to Atlas." in page
    assert fake_expensify.tool_calls == []
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["name"]) == ("expensify", "Your account")


def test_mercury_and_expensify_sit_on_the_finance_shelf_changing_nothing(rpc: Rpc) -> None:
    connectors = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}

    mercury, expensify = connectors["mercury"], connectors["expensify"]
    assert (mercury["shelf"], mercury["connects_by"], mercury["offered"]) == (
        "finance",
        "sign_in",
        True,
    )
    assert mercury["reads"] == (
        "your company's accounts, balances, transactions, cards, invoices and customers, as your"
        " Mercury role allows"
    )
    assert (expensify["shelf"], expensify["connects_by"], expensify["offered"]) == (
        "finance",
        "sign_in",
        True,
    )
    assert expensify["reads"] == "your expenses, reports, reimbursements, receipts and trips"
    assert mercury["may_draft"] is None and expensify["may_draft"] is None
    assert {"mercury", "expensify"} <= set(rpc.call("connection.list")["providers"])


def test_did_the_acme_wire_land_reads_mercury_with_money_shown(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_mercury: FakeMercury
) -> None:
    connect(rpc, browser, fake_mercury, PRIYA_AT_ACME)
    fake_mercury.answer("listTransactions", {"total": 1, "transactions": [WIRE]})

    result, step = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {
            "app": "mercury",
            "action": "transactions_list",
            "arguments": {"account_id": "acc-1", "search": "Acme", "start": "2026-10-01"},
        },
    )

    assert fake_mercury.tool_calls[-1] == (
        "listTransactions",
        {"accountId": "acc-1", "search": "Acme", "start": "2026-10-01"},
        "priya@acme.com",
    )
    [answered] = result["accounts"]
    assert answered["account"] == "Acme Corp (Mercury)"
    [wire] = answered["response"]["transactions"]
    assert wire["amount"] == {"amount_minor": 2500050, "currency": "USD", "display": "$25,000.50"}
    assert step["ok"] is True


def test_finding_last_months_dinner_searches_expensify_in_the_reps_words(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_expensify: FakeExpensify
) -> None:
    connect(rpc, browser, fake_expensify, PRIYA)
    fake_expensify.answer("search", {"text": "Dinner with Acme, Nobu, $184.50, 2026-09-14"})

    result, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {
            "app": "Expensify",
            "action": "search",
            "arguments": {"query": "last month's dinner with Acme"},
        },
    )

    assert fake_expensify.tool_calls == [
        ("search", {"query": "last month's dinner with Acme"}, "priya@acme.com")
    ]
    [answered] = result["accounts"]
    assert answered["account"] == "Your account (Expensify)"
    assert "Nobu, $184.50" in answered["response"]["text"]


def test_finance_actions_offers_mercury_and_expensify_reads_alone(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_mercury: FakeMercury,
    fake_expensify: FakeExpensify,
) -> None:
    connect(rpc, browser, fake_mercury, PRIYA_AT_ACME)
    connect(rpc, browser, fake_expensify, PRIYA)

    result, _ = run_tool(fake_openai, rpc, "ListFinanceActions", {})

    listed = [(a["app"], a["action"], a["does"]) for a in result["actions"]]
    assert ("mercury", "transactions_list", "read") in listed
    assert ("expensify", "search", "read") in listed
    assert {does for _, _, does in listed} == {"read"}


@pytest.mark.parametrize(
    ("app", "action", "refusal"),
    [
        ("mercury", "category_set", "Atlas never changes anything in Mercury: do it in Mercury."),
        (
            "expensify",
            "expense_create",
            "Atlas never changes anything in Expensify: do it in Expensify.",
        ),
        (
            "mercury",
            "send_money",
            "Atlas never moves money between bank accounts, whatever the ask: do it in Mercury.",
        ),
        (
            "mercury",
            "transfer",
            "Atlas never moves money between bank accounts, whatever the ask: do it in Mercury.",
        ),
    ],
)
def test_a_change_in_mercury_or_expensify_is_refused_plainly_before_any_request(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_mercury: FakeMercury,
    fake_expensify: FakeExpensify,
    app: str,
    action: str,
    refusal: str,
) -> None:
    connect(rpc, browser, fake_mercury, PRIYA_AT_ACME)
    connect(rpc, browser, fake_expensify, PRIYA)
    asked = (len(fake_mercury.requests), len(fake_expensify.requests))

    result, step = run_tool(
        fake_openai,
        rpc,
        "ProposeFinanceChange",
        {"app": app, "action": action, "arguments": {"amount": 5000}},
    )

    assert result["error"] == refusal
    assert step["ok"] is False
    assert (len(fake_mercury.requests), len(fake_expensify.requests)) == asked
    assert rpc.call("approval.list")["cards"] == []
