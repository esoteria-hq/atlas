"""Navan through its MCP server: chat reads the user's trips and spend, and refuses a change."""

import pytest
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


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "body"),
    [(502, "<html>Bad Gateway</html>"), (401, "")],
)
async def test_navan_userinfo_http_error_with_non_json_body_reports_status(
    status: int, body: str
) -> None:
    import httpx

    from atlas.integrations.navan import NAVAN
    from atlas.integrations.oauth import OAuthError, Tokens

    transport = httpx.MockTransport(lambda _request: httpx.Response(status, text=body))
    async with httpx.AsyncClient(transport=transport) as http:
        with pytest.raises(OAuthError) as failed:
            await NAVAN.account(http, Tokens("tok", None, 0.0, ()))

    assert (failed.value.error, failed.value.description) == (
        "profile_failed",
        f"Navan answered {status}.",
    )
