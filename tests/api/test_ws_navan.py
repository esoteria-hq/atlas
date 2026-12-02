"""Navan: the rep connects through Navan's MCP server as themselves (who signed in read from Navan's
userinfo), Navan sits on the Finance shelf with nothing it may change yet, and chat reads the rep's
trips and spend at once; a change is refused plainly before any request, since no rep-level Navan
change is confirmed. A company on single sign-on that hasn't switched MCP on gets Navan's words
and what their admin must do, with the admin's page, and nothing is connected."""

from fastapi.testclient import TestClient

from tests.api.finance_chat import connect, query, run_tool
from tests.api.rpc import Rpc
from tests.fakes.fake_finance_mcp import FinanceUser
from tests.fakes.fake_navan import AUTHORIZE_URL, MCP_OFF, MCP_URL, USERINFO_URL, FakeNavan
from tests.fakes.fake_openai import FakeOpenAI

PRIYA = FinanceUser("auth0|priya", "Priya@Acme.com", "Priya", "Rao", "acme")
ADMIN_PAGE = "https://app.navan.com/app/admin2/company/integrations"


def test_connecting_navan_signs_in_as_the_rep_and_reads_who_from_navan(
    rpc: Rpc, browser: TestClient, fake_navan: FakeNavan
) -> None:
    url = rpc.call("connection.start", {"provider": "navan"})["url"]
    [registration] = fake_navan.registrations
    page = connect(rpc, browser, fake_navan, PRIYA)

    assert url.startswith(AUTHORIZE_URL + "?")
    assert query(url)["resource"] == MCP_URL
    assert set(registration.body["scope"].split()) == {
        "openid",
        "email",
        "profile",
        "offline_access",
    }
    assert "priya@acme.com is connected. You can go back to Atlas." in page
    assert [str(r.url) for r in fake_navan.requests if r.url.path == "/userinfo"] == [USERINFO_URL]
    assert fake_navan.tool_calls == []
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "navan",
        "priya@acme.com",
        "Priya Rao",
    )


def test_navan_sits_on_the_finance_shelf_changing_nothing_yet(rpc: Rpc) -> None:
    connectors = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}

    navan = connectors["navan"]
    assert (navan["shelf"], navan["connects_by"], navan["offered"]) == ("finance", "sign_in", True)
    assert navan["reads"] == "your trips, travel and expenses, and spend by vendor or category"
    assert navan["may_draft"] is None
    assert "navan" in rpc.call("connection.list")["providers"]


def test_a_company_on_single_sign_on_without_mcp_is_told_its_admin_must_switch_it_on(
    rpc: Rpc, browser: TestClient, fake_navan: FakeNavan
) -> None:
    fake_navan.mcp_off("acme")

    page = connect(rpc, browser, fake_navan, PRIYA)

    said = (
        "Not connected: your company signs in to Navan through single sign-on, so a Navan admin"
        " must switch on MCP first, under Company, then Integrations, in Navan's admin. Send them"
        " this link; once they have, connect again from Atlas."
        f" Navan said: “{MCP_OFF}”"
    )
    listed = rpc.call("connection.list")
    assert listed["connections"] == []
    assert listed["sign_in_problem"] == {
        "provider": "navan",
        "text": said,
        "admin_link": ADMIN_PAGE,
    }
    assert "single sign-on" in page and ADMIN_PAGE in page


def test_chat_reads_the_reps_navan_trips_and_spend_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_navan: FakeNavan
) -> None:
    connect(rpc, browser, fake_navan, PRIYA)
    fake_navan.answer("list_trips", {"trips": [{"destination": "Austin", "start": "2026-10-20"}]})

    trips, step = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {"app": "navan", "action": "trips_list", "arguments": {"status": "upcoming"}},
    )
    spend, _ = run_tool(
        fake_openai,
        rpc,
        "RunFinanceRead",
        {
            "app": "Navan",
            "action": "spend_summary",
            "arguments": {"from_date": "2026-09-01", "to_date": "2026-09-30", "group_by": "vendor"},
        },
    )

    assert fake_navan.tool_calls == [
        ("list_trips", {"status": "upcoming"}, "Priya@Acme.com"),
        (
            "summarize_spend",
            {"from_date": "2026-09-01", "to_date": "2026-09-30", "group_by": "vendor"},
            "Priya@Acme.com",
        ),
    ]
    [answered] = trips["accounts"]
    assert answered["account"] == "priya@acme.com (Navan)"
    assert answered["response"]["trips"][0]["destination"] == "Austin"
    assert step["ok"] is True
    assert spend["action"] == "spend_summary"


def test_a_navan_change_is_refused_plainly_before_any_request(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_navan: FakeNavan
) -> None:
    connect(rpc, browser, fake_navan, PRIYA)
    asked = len(fake_navan.requests)

    result, step = run_tool(
        fake_openai,
        rpc,
        "ProposeFinanceChange",
        {"app": "navan", "action": "receipt_add", "arguments": {"expense_id": "e-1"}},
    )

    assert result["error"] == "Atlas can't change anything in Navan yet: do it in Navan."
    assert step["ok"] is False
    assert len(fake_navan.requests) == asked
    assert rpc.call("approval.list")["cards"] == []
