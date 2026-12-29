"""Day.ai on CRM, Lusha, LeadMagic, Dropcontact and Bouncer on Find people, and Explorium on
Research, each reached through its MCP server and switched off until its vendor permits apps like
Atlas."""

import json
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import apps
from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app
from tests.api.rpc import Rpc
from tests.api.slack_cards import card_of
from tests.api.tool_results import result_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.mcp_prospecting_vendors import serve_explorium_tools, serve_lusha_tools
from tests.fakes.mcp_vendors import serve_dayai_tools

type Json = dict[str, Any]

PRIYA = VendorUser("priya@acme.com", name="Priya Rao", team="1001")
SWITCHED_OFF = ("dayai", "lusha", "leadmagic", "dropcontact", "bouncer", "explorium")
NAMES = {
    "dayai": "Day.ai",
    "lusha": "Lusha",
    "leadmagic": "LeadMagic",
    "dropcontact": "Dropcontact",
    "bouncer": "Bouncer",
    "explorium": "Explorium",
}


@pytest.fixture
def fakes(
    fake_crm_apps: dict[str, FakeMcpVendor], fake_prospecting_apps: dict[str, FakeMcpVendor]
) -> dict[str, FakeMcpVendor]:
    every = {**fake_crm_apps, **fake_prospecting_apps}
    return {app: every[app] for app in SWITCHED_OFF}


@pytest.fixture
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    switched_on = tuple(
        replace(app, switched_off=None) if app.id in SWITCHED_OFF else app for app in apps.APPS
    )
    monkeypatch.setattr(apps, "APPS", switched_on)


def connected(rpc: Rpc, browser: TestClient, fake: FakeMcpVendor) -> FakeMcpVendor:
    connect_app(rpc, browser, fake, PRIYA)
    fake.requests.clear()
    return fake


def propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[Json, Json]:
    fake_openai.reply(ToolCall("RunAppAction", arguments, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Go ahead")
    output = result_item(fake_openai, "call-1")["output"]
    return card_of(events), json.loads(output)


def test_dayai_knows_atlas_by_the_secret_its_registration_gave_at_sign_in_and_each_refresh(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fakes: dict[str, FakeMcpVendor],
    switched_on: None,
    clock: MovableClock,
) -> None:
    dayai = fakes["dayai"]
    serve_dayai_tools(dayai)
    connect_app(rpc, browser, dayai, PRIYA)
    clock.now += timedelta(hours=2)

    result, _ = run_tool(
        fake_openai, rpc, "RunAppAction", {"app": "dayai", "action": "list_campaigns"}
    )

    assert result["response"] == {"campaigns": [{"id": "camp-7", "title": "Q4 expansion"}]}
    [registered] = dayai.registrations
    # Atlas asked to be a public client; Day.ai gave a secret anyway, which its token endpoint
    # asks for.
    assert registered.body["token_endpoint_auth_method"] == "none"
    [exchange] = [r for r in dayai.requests if r.form.get("grant_type") == "authorization_code"]
    [refreshed] = dayai.refreshes
    assert exchange.form["client_secret"] == refreshed.form["client_secret"] == "dayai-secret-1"


@pytest.fixture
def dayai(
    rpc: Rpc, browser: TestClient, fakes: dict[str, FakeMcpVendor], switched_on: None
) -> FakeMcpVendor:
    serve_dayai_tools(fakes["dayai"])
    return connected(rpc, browser, fakes["dayai"])


@pytest.fixture
def lusha(
    rpc: Rpc, browser: TestClient, fakes: dict[str, FakeMcpVendor], switched_on: None
) -> FakeMcpVendor:
    serve_lusha_tools(fakes["lusha"])
    return connected(rpc, browser, fakes["lusha"])


@pytest.fixture
def explorium(
    rpc: Rpc, browser: TestClient, fakes: dict[str, FakeMcpVendor], switched_on: None
) -> FakeMcpVendor:
    serve_explorium_tools(fakes["explorium"])
    return connected(rpc, browser, fakes["explorium"])


# Tools each vendor's docs say delete, or touch members, admins, billing or keys.
NEVER_RUN = [
    ("dayai", "manage_workspace_members"),
    ("dayai", "assistant_settings"),
    ("dayai", "manage_skills"),
    ("dayai", "connect_slack"),
    ("lusha", "table_delete"),
    ("lusha", "purchase_options"),
    ("lusha", "create_webhook"),
    ("lusha", "regenerate_account_secret"),
    ("lusha", "credits_top_up"),
    ("leadmagic", "delete_sheet_rows"),
    ("leadmagic", "delete_suppression_list"),
    ("bouncer", "delete_batch"),
    ("explorium", "delete-prospects-list"),
]
