"""Day.ai on CRM, Lusha, LeadMagic, Dropcontact and Bouncer on Find people, and Explorium on
Research, each reached through its MCP server and switched off until its vendor permits apps like
Atlas: missing from the Connectors page and refused at Connect with nothing sent. Once on, each
signs in on its own page as its live metadata lays it out (Day.ai's registration giving a secret
its token endpoint asks for, Dropcontact's issuer ending in a slash, Explorium's server naming no
sign-in server, so its own host is); a Lusha phone reveal waits on a cost card at 5 credits,
starting a Day.ai campaign waits on a launch card while an email the rep asks Day.ai to send goes
at once, an Explorium fetch with its intent filter costs twice as much, and each one's never tools
are refused by name with nothing sent."""

import json
from dataclasses import replace
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import apps
from tests.api.apollo_chat import run_tool
from tests.api.app_sign_ins import connect_app, query, start
from tests.api.rpc import Rpc, RpcError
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
    """The six apps' MCP and sign-in servers, by app id."""
    every = {**fake_crm_apps, **fake_prospecting_apps}
    return {app: every[app] for app in SWITCHED_OFF}


@pytest.fixture
def switched_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """The six apps' entries as they will be once each vendor permits apps like Atlas."""
    switched_on = tuple(
        replace(app, switched_off=None) if app.id in SWITCHED_OFF else app for app in apps.APPS
    )
    monkeypatch.setattr(apps, "APPS", switched_on)


def connected(rpc: Rpc, browser: TestClient, fake: FakeMcpVendor) -> FakeMcpVendor:
    """Priya's connection to the app `fake` serves; its requests start empty after."""
    connect_app(rpc, browser, fake, PRIYA)
    fake.requests.clear()
    return fake


def propose(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[Json, Json]:
    """A chat run in which the model calls RunAppAction once: the card it proposed and what the
    tool gave back to the model."""
    fake_openai.reply(ToolCall("RunAppAction", arguments, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Go ahead")
    output = result_item(fake_openai, "call-1")["output"]
    return card_of(events), json.loads(output)


@pytest.mark.parametrize("app", SWITCHED_OFF)
def test_each_is_switched_off_missing_from_the_page_and_refused_with_nothing_sent(
    rpc: Rpc, fakes: dict[str, FakeMcpVendor], app: str
) -> None:
    listed = [c["id"] for c in rpc.call("connector.list")["connectors"]]
    with pytest.raises(RpcError) as refused:
        start(rpc, app)

    assert app not in listed
    name = NAMES[app]
    assert refused.value.message == (
        f"Atlas can't connect {name} until {name} allows apps like Atlas to use it."
    )
    assert fakes[app].requests == []


@pytest.mark.parametrize(
    ("app", "page", "scopes", "resource"),
    [
        (
            "dayai",
            "https://day.ai/integrations/authorize",
            "assistant:*:use",
            "https://day.ai/api/mcp",
        ),
        # Lusha's MCP server is at its host's root.
        ("lusha", "https://auth.lusha.com/oauth-ui/authorize", "mcp", "https://mcp.lusha.com"),
        # LeadMagic's Clerk server gives a refresh token only with offline_access.
        (
            "leadmagic",
            "https://clerk.leadmagic.io/oauth/authorize",
            "mcp_all offline_access",
            "https://mcp.leadmagic.io/mcp",
        ),
        # Dropcontact's sign-in server is named with a closing slash, by its metadata too.
        (
            "dropcontact",
            "https://mcp.dropcontact.com/authorize",
            "openid email offline_access",
            "https://mcp.dropcontact.com/mcp",
        ),
        (
            "bouncer",
            "https://api.usebouncer.com/mcp/oauth2/authorize",
            "bouncer",
            "https://api.usebouncer.com/mcp",
        ),
        # Explorium's server serves no resource metadata and its sign-in server names no scopes.
        (
            "explorium",
            "https://mcp-v2.explorium.ai/authorize",
            None,
            "https://mcp-v2.explorium.ai/mcp",
        ),
    ],
)
def test_once_on_each_signs_in_on_its_own_page_asking_its_scopes(
    rpc: Rpc,
    browser: TestClient,
    fakes: dict[str, FakeMcpVendor],
    switched_on: None,
    app: str,
    page: str,
    scopes: str | None,
    resource: str,
) -> None:
    fake = fakes[app]

    url = start(rpc, app)
    code = fake.sign_in(url, PRIYA)
    browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == page
    assert (query(url).get("scope"), query(url)["resource"]) == (scopes, resource)
    [connection] = rpc.call("connection.list")["connections"]
    # None publishes what its account read answers, so each is the rep's one account there.
    assert (connection["provider"], connection["state"], connection["address"]) == (
        app,
        "connected",
        "",
    )


def test_once_on_each_sits_on_its_shelf(rpc: Rpc, switched_on: None) -> None:
    listed = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}

    assert {app: listed[app]["shelf"] for app in SWITCHED_OFF} == {
        "dayai": "crm",
        "lusha": "find_people",
        "leadmagic": "find_people",
        "dropcontact": "find_people",
        "bouncer": "find_people",
        "explorium": "research",
    }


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
    """Priya's Day.ai, switched on and connected, its server listing some of Day.ai's tools."""
    serve_dayai_tools(fakes["dayai"])
    return connected(rpc, browser, fakes["dayai"])


def test_starting_a_dayai_campaigns_drafting_waits_on_a_launch_card_sending_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, dayai: FakeMcpVendor
) -> None:
    launch = {"app": "dayai", "action": "draft_campaign_outreach"}

    card, output = propose(fake_openai, rpc, {**launch, "arguments": {"campaignId": "camp-7"}})

    assert card["kind"] == "app.launch"
    shown = card["app_launch"]
    assert (shown["app"], shown["action"], shown["called"]) == (
        "Day.ai",
        "draft_campaign_outreach",
        "campaign",
    )
    assert (shown["campaign"], shown["people"]) == ("camp-7", None)
    assert output["message"].startswith("Proposed")
    assert dayai.tool_calls == []


def test_an_email_the_rep_asks_dayai_to_send_goes_at_once(
    fake_openai: FakeOpenAI, rpc: Rpc, dayai: FakeMcpVendor
) -> None:
    email = {"to": "anna@werk1.de", "subject": "Pilot", "body": "Shall we start in May?"}

    result, step = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "dayai", "action": "send_email", "arguments": email},
    )

    assert result["response"] == {"sent": True, "to": "anna@werk1.de"}
    assert dayai.tool_calls == [("send_email", email)]
    assert step["ok"] is True


@pytest.fixture
def lusha(
    rpc: Rpc, browser: TestClient, fakes: dict[str, FakeMcpVendor], switched_on: None
) -> FakeMcpVendor:
    """Priya's Lusha, switched on and connected, its server listing some of Lusha's tools."""
    serve_lusha_tools(fakes["lusha"])
    return connected(rpc, browser, fakes["lusha"])


def test_a_lusha_phone_reveal_proposes_a_cost_card_at_5_credits_spending_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, lusha: FakeMcpVendor
) -> None:
    reveal = {"requestId": "req-1", "contactIds": ["c-1"], "revealPhones": True}

    card, _ = propose(
        fake_openai,
        rpc,
        {"app": "lusha", "action": "prospecting_contact_enrich", "arguments": reveal},
    )

    assert card["kind"] == "credits.spend"
    shown = card["app_action"]
    # A phone costs 5 credits, and Lusha charges at least 1 even when it finds nothing.
    assert (shown["estimated_credits"], shown["up_to"], shown["balance"]) == (5.0, False, 2380.0)
    assert [tool for tool, _ in lusha.tool_calls] == ["account_usage"]


def test_a_lusha_email_reveal_costs_a_credit_a_contact(
    fake_openai: FakeOpenAI, rpc: Rpc, lusha: FakeMcpVendor
) -> None:
    reveal = {"requestId": "req-1", "contactIds": ["c-1", "c-2"], "revealEmails": True}

    card, _ = propose(
        fake_openai,
        rpc,
        {"app": "lusha", "action": "prospecting_contact_enrich", "arguments": reveal},
    )

    assert card["app_action"]["estimated_credits"] == 2.0


@pytest.fixture
def explorium(
    rpc: Rpc, browser: TestClient, fakes: dict[str, FakeMcpVendor], switched_on: None
) -> FakeMcpVendor:
    """Priya's Explorium, switched on and connected, its server listing some of its tools."""
    serve_explorium_tools(fakes["explorium"])
    return connected(rpc, browser, fakes["explorium"])


@pytest.mark.parametrize(
    ("filters", "estimate"),
    [
        ({"job_level": {"values": ["vp"]}}, 40.0),
        # Bombora's intent topics cost 2 credits a result rather than 1.
        ({"job_level": {"values": ["vp"]}, "business_intent_topics": {"values": ["crm"]}}, 80.0),
    ],
)
def test_an_explorium_fetch_costs_a_credit_a_result_and_two_with_its_intent_filter(
    fake_openai: FakeOpenAI, rpc: Rpc, explorium: FakeMcpVendor, filters: Json, estimate: float
) -> None:
    fetch = {"filters": filters, "page_size": 40}

    card, _ = propose(
        fake_openai, rpc, {"app": "explorium", "action": "fetch-prospects", "arguments": fetch}
    )

    shown = card["app_action"]
    # Charged only for the records it returns; Explorium's server has no balance read.
    assert (shown["estimated_credits"], shown["up_to"], shown["balance"]) == (estimate, True, None)


def test_an_explorium_fetch_asking_more_than_100_results_is_held_to_100(
    fake_openai: FakeOpenAI, rpc: Rpc, explorium: FakeMcpVendor
) -> None:
    fetch: Json = {"filters": {}, "page_size": 5000}

    card, _ = propose(
        fake_openai, rpc, {"app": "explorium", "action": "fetch-prospects", "arguments": fetch}
    )

    assert card["app_action"]["estimated_credits"] == 100.0


# Each one's documented tools that delete, touch its members, admins, billing or keys, or reach
# another product, and tools named as Lusha's top-up, secret and webhooks might be (its webhooks
# are never offered, whatever it calls them).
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


@pytest.mark.parametrize(("app", "action"), NEVER_RUN)
def test_each_never_offered_tool_is_refused_by_name_with_nothing_sent(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fakes: dict[str, FakeMcpVendor],
    switched_on: None,
    app: str,
    action: str,
) -> None:
    result, step = run_tool(fake_openai, rpc, "RunAppAction", {"app": app, "action": action})

    name = NAMES[app]
    assert result["error"].endswith(
        f"{name}'s {action}. Tell the user they can do it in {name} themselves."
    )
    assert step["ok"] is False
    assert all(fake.requests == [] for fake in fakes.values())
