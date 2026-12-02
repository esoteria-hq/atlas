"""ActiveCampaign, an app at the rep's own address on the CRM shelf: switched off until
ActiveCampaign permits apps like Atlas (its terms, 5.1), so missing from the Connectors page and
refused at Connect with nothing sent; once on, the rep pastes their account's MCP server address
and signs in there. Reads run at once; requested campaign/broadcast sends wait on launch review,
while automation enrollment and administration remain excluded."""

from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import apps
from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import query
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.mcp_own_address_vendors import ACTIVECAMPAIGN_ACME

type Json = dict[str, Any]

PRIYA = VendorUser("priya@acme.com", name="Priya Rao")


@pytest.fixture
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """ActiveCampaign's entry as it will be once ActiveCampaign permits apps like Atlas."""
    switched_on = tuple(
        replace(app, switched_off=None) if app.id == "activecampaign" else app for app in apps.APPS
    )
    monkeypatch.setattr(apps, "APPS", switched_on)


def _start(rpc: Rpc, address: str) -> Json:
    return rpc.call(
        "connection.start", {"provider": "activecampaign", "settings": {"address": address}}
    )


def test_activecampaign_is_switched_off_missing_from_the_page_and_refused_with_nothing_sent(
    rpc: Rpc, fake_activecampaign: FakeMcpVendor
) -> None:
    connectors = rpc.call("connector.list")["connectors"]

    with pytest.raises(RpcError) as refused:
        _start(rpc, ACTIVECAMPAIGN_ACME)

    assert "activecampaign" not in [c["id"] for c in connectors]
    assert refused.value.message == (
        "Atlas can't connect ActiveCampaign until ActiveCampaign allows apps like Atlas to use it."
    )
    assert fake_activecampaign.requests == []


@pytest.fixture
def activecampaign(
    rpc: Rpc, browser: TestClient, fake_activecampaign: FakeMcpVendor, switched_on: None
) -> FakeMcpVendor:
    """Priya's ActiveCampaign, switched on and connected at the MCP server address she pasted,
    its server listing some of ActiveCampaign's tools; its requests start empty after."""
    serve_activecampaign_tools(fake_activecampaign)
    started = _start(rpc, ACTIVECAMPAIGN_ACME)
    code = fake_activecampaign.sign_in(started["url"], PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(started["url"])["state"]})
    fake_activecampaign.requests.clear()
    return fake_activecampaign


def test_once_on_activecampaign_asks_its_mcp_server_address_and_signs_in_there(
    rpc: Rpc, browser: TestClient, fake_activecampaign: FakeMcpVendor, switched_on: None
) -> None:
    [tile] = [c for c in rpc.call("connector.list")["connectors"] if c["id"] == "activecampaign"]

    started = _start(rpc, ACTIVECAMPAIGN_ACME)
    code = fake_activecampaign.sign_in(started["url"], PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(started["url"])["state"]})

    assert (tile["shelf"], tile["connects_by"]) == ("crm", "sign_in")
    [address] = tile["settings"]
    assert (address["id"], address["asked"]) == ("address", "before_sign_in")
    assert "Settings, then Developer" in address["help"]
    parts = urlsplit(str(started["url"]))
    assert parts.netloc == started["sign_in_host"] == "acme.activehosted.com"
    assert query(started["url"])["resource"] == ACTIVECAMPAIGN_ACME
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["address"] == "acme.activehosted.com"
    # The whole address she pasted: its server is at its path, not at the account's root.
    assert connection["settings"] == {"address": ACTIVECAMPAIGN_ACME}


def test_activecampaigns_contacts_are_read_at_once_at_the_accounts_own_server(
    fake_openai: FakeOpenAI, rpc: Rpc, activecampaign: FakeMcpVendor
) -> None:
    read = {"app": "activecampaign", "action": "list_contacts", "arguments": {"search": "acme"}}

    result, _ = run_tool(fake_openai, rpc, "RunAppAction", read)

    assert result["response"] == {"contacts": [{"id": "88", "email": "anna@acme.com"}]}
    assert activecampaign.tool_calls == [("list_contacts", {"search": "acme"})]
    assert {str(r.url) for r in activecampaign.mcp_requests} == {ACTIVECAMPAIGN_ACME}


@pytest.mark.parametrize(
    ("action", "arguments", "launch"),
    [
        # None of its documented tools sends or schedules one; one it adds later waits too.
        (
            "send_campaign",
            {"campaign_id": "31"},
            {"called": "campaign", "campaign": "31", "people": None},
        ),
        (
            "schedule_broadcast",
            {"campaign_id": "32", "date": "2026-10-20 09:00"},
            {"called": "broadcast", "campaign": "32", "people": None},
        ),
    ],
)
def test_sending_a_campaign_waits_on_a_launch_card_sending_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    activecampaign: FakeMcpVendor,
    action: str,
    arguments: Json,
    launch: Json,
) -> None:
    activecampaign.add_tool(action, {"ok": True})
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "activecampaign", "action": action, "arguments": arguments},
            call_id="call-1",
        )
    )
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]

    card = card_of(rpc.submit(session_id, "Start the onboarding automation for Anna"))

    assert card["kind"] == "app.launch"
    assert card["account"] == "acme.activehosted.com"
    assert {key: card["app_launch"][key] for key in launch} == launch
    assert (card["app_launch"]["app"], card["app_launch"]["action"]) == ("ActiveCampaign", action)
    assert activecampaign.tool_calls == []


@pytest.mark.parametrize(
    "action",
    [
        "list_groups",
        "create_list_group_permission",
        "update_deal_pipeline",
        "add_contact_to_automation",
    ],
)
def test_activecampaigns_user_groups_and_permissions_are_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, activecampaign: FakeMcpVendor, action: str
) -> None:
    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "activecampaign", "action": action}
    )

    assert result == {
        "error": f"Atlas never runs ActiveCampaign's {action}. Tell the user they can do it in"
        " ActiveCampaign themselves."
    }
    assert activecampaign.requests == []


def serve_activecampaign_tools(fake: FakeMcpVendor) -> None:
    """Some of the tools an ActiveCampaign account's MCP server lists
    (developers.activecampaign.com/page/mcp-available-tools, 2026-10-12), in its words."""
    fake.add_tool(
        "list_contacts",
        {"contacts": [{"id": "88", "email": "anna@acme.com"}]},
        description="Search contacts by segment, form, list or tag.",
    )
    fake.add_tool(
        "add_contact_to_automation",
        {"contactAutomation": {"id": "501"}},
        description="Manually start an automation for a contact.",
    )
