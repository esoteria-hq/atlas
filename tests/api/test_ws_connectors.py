"""The Connectors list: every connector this Atlas knows, whether this server offers it, and the
user's connections under each with where they stand."""

from dataclasses import replace
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from atlas import apps
from atlas.api.app import create_app
from atlas.api.connectors import connectors
from atlas.api.contracts.connections import KeyProvider, Provider, SignInOrKeyProvider
from atlas.api.contracts.connectors import ConnectorView
from tests.api.google_accounts import connect_google
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.key_file import hold_clients

type Json = dict[str, Any]


def listed_on_a_server(fake_openai: FakeOpenAI) -> list[Json]:
    with (
        rep_client(create_app(openai=fake_openai.client())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        return Rpc(socket).call("connector.list")["connectors"]


@pytest.fixture
def on_a_full_server(fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch) -> list[Json]:
    hold_clients(monkeypatch)
    return listed_on_a_server(fake_openai)


def by_id(connectors: list[Json], connector_id: str) -> Json:
    return next(c for c in connectors if c["id"] == connector_id)


def with_no_why(tile: Json) -> Json:
    assert tile["why"] is None
    return {key: value for key, value in tile.items() if key != "why"}


_ALL_FULL_SERVER_CONNECTORS: list[tuple[str, str, str, bool]] = [
    ("hubspot", "crm", "sign_in", True),
    ("salesforce", "crm", "sign_in", True),
    ("pipedrive", "crm", "sign_in_or_key", True),
    ("attio", "crm", "sign_in", True),
    ("close", "crm", "sign_in", True),
    ("folk", "crm", "sign_in", True),
    ("streak", "crm", "sign_in", True),
    ("activecampaign", "crm", "sign_in", True),
    ("copper", "crm", "sign_in", True),
    ("nutshell", "crm", "key", True),
    ("intercom", "crm", "key", True),
    ("dataverse", "crm", "sign_in", True),
    ("zoho_crm", "crm", "sign_in", True),
    ("apollo", "find_people", "sign_in", True),
    ("hunter", "find_people", "sign_in", True),
    ("prospeo", "find_people", "sign_in", True),
    ("rocketreach", "find_people", "sign_in", True),
    ("anymailfinder", "find_people", "sign_in", True),
    ("findymail", "find_people", "sign_in", True),
    ("signalhire", "find_people", "key", True),
    ("tomba", "find_people", "sign_in", True),
    ("icypeas", "find_people", "key", True),
    ("blitz", "find_people", "key", True),
    ("reddit", "research", "sign_in", False),
    ("xquik", "research", "key", True),
    ("x_official", "research", "key", True),
    ("youtube", "research", "key", True),
    ("scrapecreators", "research", "key", True),
    ("clay", "research", "key", True),
    ("theirstack", "research", "sign_in", True),
    ("storeleads", "research", "sign_in", True),
    ("coresignal", "research", "key", True),
    ("monid", "research", "sign_in", True),
    ("treg", "research", "sign_in", True),
    ("firecrawl", "research", "key", True),
    ("exa", "research", "key", True),
    ("apify", "research", "key", True),
    ("bright_data", "research", "key", True),
    ("instantly", "outreach", "key", True),
    ("mailgun", "outreach", "key", True),
    ("agentmail", "outreach", "key", True),
    ("twilio", "outreach", "key", True),
    ("whatsapp_business", "outreach", "key", True),
    ("linkedin_publish", "outreach", "sign_in", True),
    ("shopify", "outreach", "key", True),
    ("google_ads", "outreach", "key", True),
    ("meta_ads", "outreach", "key", True),
    ("instagram", "outreach", "key", True),
    ("n8n", "automation", "sign_in", True),
    ("okta", "automation", "key", True),
    ("gusto", "automation", "sign_in", True),
    ("x", "automation", "sign_in", True),
    ("google_analytics", "automation", "key", True),
    ("google_search_console", "automation", "key", True),
    ("square", "automation", "key", True),
    ("plaid", "automation", "key", True),
    ("mixpanel", "automation", "key", True),
    ("workday", "automation", "key", True),
    ("stripe", "finance", "sign_in_or_key", True),
    ("link", "finance", "sign_in", True),
    ("quickbooks", "finance", "sign_in", True),
    ("xero", "finance", "sign_in", True),
    ("ramp", "finance", "sign_in", True),
    ("brex", "finance", "sign_in", True),
    ("mercury", "finance", "sign_in", True),
    ("expensify", "finance", "sign_in", True),
    ("navan", "finance", "sign_in", True),
    ("zoho_books", "finance", "sign_in", True),
    ("google", "mail_and_calendar", "sign_in", True),
    ("microsoft", "mail_and_calendar", "sign_in", True),
    # Apps on their own MCP servers and key APIs.
    ("calendly", "mail_and_calendar", "sign_in", True),
    ("fireflies", "mail_and_calendar", "sign_in", True),
    ("zoom", "mail_and_calendar", "key", True),
    ("slack", "chat", "sign_in", True),
    ("figma", "docs", "sign_in_or_key", True),
    ("notion", "docs", "sign_in_or_key", True),
    ("dropbox", "docs", "sign_in", True),
    ("gamma", "docs", "sign_in", True),
    ("canva", "docs", "sign_in", True),
    ("miro", "docs", "sign_in", True),
    ("glean", "docs", "key", True),
    ("docusign", "docs", "sign_in", True),
    ("box", "docs", "key", True),
    ("atlassian", "projects", "sign_in", True),
    ("asana", "projects", "sign_in", True),
    ("monday", "projects", "sign_in", True),
    ("clickup", "projects", "sign_in", True),
    ("todoist", "projects", "sign_in", True),
    ("airtable", "projects", "sign_in", True),
    ("zoho_desk", "projects", "sign_in", True),
    ("linear", "code", "sign_in_or_key", True),
    ("github", "code", "sign_in_or_key", True),
    ("datadog", "code", "key", True),
    ("pagerduty", "code", "key", True),
    ("aws", "code", "key", True),
    ("bigquery", "code", "key", True),
    ("snowflake", "code", "key", True),
]


def test_a_server_holding_every_client_offers_every_connector_on_its_shelf(
    on_a_full_server: list[Json],
) -> None:
    assert [
        (c["id"], c["shelf"], c["connects_by"], c["offered"]) for c in on_a_full_server
    ] == _ALL_FULL_SERVER_CONNECTORS


def test_streak_and_store_leads_say_the_plan_their_mcp_servers_need(
    on_a_full_server: list[Json],
) -> None:
    # Streak's MCP server works only on its Pro plans; Store Leads' only for customers with API
    # access, on its Pro plan or higher.
    assert by_id(on_a_full_server, "streak")["reads"].endswith("(needs a Streak Pro plan or above)")
    assert by_id(on_a_full_server, "storeleads")["reads"].endswith(
        "(needs a Store Leads Pro plan or above)"
    )


def test_every_connector_says_what_it_is_for_in_a_line_of_its_own(
    on_a_full_server: list[Json],
) -> None:
    for connector in on_a_full_server:
        what = connector["what"]
        assert what.strip() and len(what) <= 60, connector["id"]
        assert what.lower() != connector["reads"].lower(), connector["id"]
        assert "\u2014" not in what and not what.endswith("."), connector["id"]
    assert by_id(on_a_full_server, "notion")["what"] == "Only the pages you share"
    assert by_id(on_a_full_server, "github")["what"] == "Repositories, pull requests and issues"


def test_githubs_tile_says_atlas_reads_its_work_and_what_waits_on_a_card(
    on_a_full_server: list[Json],
) -> None:
    github = by_id(on_a_full_server, "github")
    assert github["reads"] == "pull requests, issues, code and CI in the repositories you give it"
    assert github["may_draft"] == (
        "Issues and labels; pull requests and comments after you approve. Code changes go to"
        " coding jobs"
    )


def test_n8n_at_the_reps_own_address_asks_that_address_before_its_sign_in(
    on_a_full_server: list[Json],
) -> None:
    n8n = by_id(on_a_full_server, "n8n")

    assert [setting["asked"] for setting in n8n["settings"]] == ["before_sign_in"]


SAY_WHAT_ATLAS_READS: list[Json] = [
    {
        "id": "apollo",
        "name": "Apollo",
        "what": "Finds people and their work emails",
        "shelf": "find_people",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "people and companies, your Apollo contacts and your credits",
        "may_draft": "Email lookups, which spend your credits",
        "admin_invite": False,
        "connections": [],
        "own_app": None,
    },
    {
        "id": "brex",
        "name": "Brex",
        "what": "Card spend, receipts and trips",
        "shelf": "finance",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "your card expenses, cards, limits, trips and business accounts",
        "may_draft": "Memos, attendees and receipts on your expenses, each only on your yes",
        "admin_invite": False,
        "connections": [],
        "own_app": None,
    },
    {
        "id": "mercury",
        "name": "Mercury",
        "what": "Bank accounts, balances and transactions, read-only",
        "shelf": "finance",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": (
            "your company's accounts, balances, transactions, cards, invoices and customers,"
            " as your Mercury role allows"
        ),
        "may_draft": None,
        "admin_invite": False,
        "connections": [],
        "own_app": None,
    },
    {
        "id": "expensify",
        "name": "Expensify",
        "what": "Expenses, reports and receipts, read-only",
        "shelf": "finance",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "your expenses, reports, reimbursements, receipts and trips",
        "may_draft": None,
        "admin_invite": False,
        "connections": [],
        "own_app": None,
    },
    {
        "id": "navan",
        "name": "Navan",
        "what": "Trips, travel and expenses, read-only",
        "shelf": "finance",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "your trips, travel and expenses, and spend by vendor or category",
        "may_draft": None,
        "admin_invite": False,
        "connections": [],
        "own_app": None,
    },
    {
        "id": "google",
        "name": "Google",
        "what": "Gmail, Calendar, Drive, Docs, Sheets, Slides",
        "shelf": "mail_and_calendar",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "Gmail, Calendar, Drive, Docs, Sheets and Slides",
        "may_draft": "Emails and invites",
        "admin_invite": False,
        "connections": [],
        "own_app": None,
    },
    {
        "id": "microsoft",
        "name": "Microsoft 365",
        "what": "Outlook, Calendar, OneDrive, Teams",
        "shelf": "mail_and_calendar",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "Outlook, Calendar, OneDrive, Contacts, To Do, OneNote and Teams",
        "may_draft": "Emails and invites",
        "admin_invite": False,
        "connections": [],
        "own_app": None,
    },
    {
        "id": "slack",
        "name": "Slack",
        "what": "Your channels and messages; sends what you ask",
        "shelf": "chat",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "the messages and channels you can see",
        "may_draft": "Messages",
        "admin_invite": False,
        "connections": [],
        "own_app": None,
    },
]


def test_apollo_the_finance_apps_google_microsoft_and_slack_say_what_atlas_reads_and_may_draft(
    on_a_full_server: list[Json],
) -> None:
    named = ("apollo", "brex", "mercury", "expensify", "navan", "google", "microsoft", "slack")
    assert [with_no_why(by_id(on_a_full_server, name)) for name in named] == SAY_WHAT_ATLAS_READS


_OFFERED_WITH_MICROSOFT_CLIENT_ONLY: list[tuple[str, bool]] = [
    ("hubspot", False),
    ("salesforce", False),
    ("pipedrive", True),
    # Their MCP servers let each profile register itself: no client of Esoteria's.
    ("attio", True),
    ("close", True),
    ("folk", True),
    ("streak", True),
    ("activecampaign", True),
    # Copper signs in only through the app Esoteria registers with it.
    ("copper", False),
    ("nutshell", True),
    ("intercom", True),
    ("dataverse", False),
    ("zoho_crm", False),
    ("apollo", True),
    ("hunter", True),
    ("prospeo", True),
    ("rocketreach", True),
    ("anymailfinder", True),
    ("findymail", True),
    ("signalhire", True),
    # Tomba registers each profile itself, as the MCP apps do.
    ("tomba", True),
    ("icypeas", True),
    ("blitz", True),
    ("reddit", False),
    ("xquik", True),
    ("x_official", True),
    ("youtube", True),
    ("scrapecreators", True),
    ("clay", True),
    ("theirstack", True),
    ("storeleads", True),
    ("coresignal", True),
    ("monid", True),
    ("treg", True),
    ("firecrawl", True),
    ("exa", True),
    ("apify", True),
    ("bright_data", True),
    ("instantly", True),
    ("mailgun", True),
    ("agentmail", True),
    ("twilio", True),
    ("whatsapp_business", True),
    ("linkedin_publish", False),
    ("shopify", True),
    ("google_ads", True),
    ("meta_ads", True),
    ("instagram", True),
    ("n8n", True),
    ("okta", True),
    ("gusto", True),
    ("x", False),
    ("google_analytics", True),
    ("google_search_console", True),
    ("square", True),
    ("plaid", True),
    ("mixpanel", True),
    ("workday", True),
    ("stripe", True),
    ("link", False),
    ("quickbooks", False),
    # Xero signs in only as Esoteria's Xero app.
    ("xero", False),
    ("ramp", True),
    # The finance MCP servers need nothing either: each profile registers itself with them.
    ("brex", True),
    ("mercury", True),
    ("expensify", True),
    ("navan", True),
    ("zoho_books", False),
    ("google", False),
    ("microsoft", True),
    ("calendly", True),
    ("fireflies", True),
    ("zoom", True),
    ("slack", False),
    ("figma", True),
    ("notion", True),
    # Dropbox's MCP server registers only clients it trusts.
    ("dropbox", False),
    ("gamma", True),
    # So does Canva's, at the address for clients made in its Developer Portal.
    ("canva", False),
    ("miro", True),
    ("glean", True),
    ("docusign", False),
    ("box", True),
    ("atlassian", True),
    # Asana's MCP server registers no clients.
    ("asana", False),
    ("monday", True),
    ("clickup", True),
    ("todoist", True),
    ("airtable", True),
    ("zoho_desk", False),
    ("linear", True),
    ("github", True),
    ("datadog", True),
    ("pagerduty", True),
    ("aws", True),
    ("bigquery", True),
    ("snowflake", True),
]


def test_a_connector_whose_client_secret_is_missing_is_listed_as_not_offered_here(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clients(monkeypatch, "microsoft")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "google-id")

    connectors = listed_on_a_server(fake_openai)

    assert [(c["id"], c["offered"]) for c in connectors] == _OFFERED_WITH_MICROSOFT_CLIENT_ONLY


@pytest.mark.parametrize(
    ("provider", "client_id"),
    [
        ("dataverse", "ATLAS_DATAVERSE_CLIENT_ID"),
        ("zoho_crm", "ATLAS_ZOHO_CRM_CLIENT_ID"),
        ("zoho_desk", "ATLAS_ZOHO_DESK_CLIENT_ID"),
        ("zoho_books", "ATLAS_ZOHO_BOOKS_CLIENT_ID"),
    ],
)
def test_registered_api_sign_in_requires_the_client_secret_as_well_as_the_id(
    fake_openai: FakeOpenAI,
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    client_id: str,
) -> None:
    monkeypatch.setenv(client_id, "registered-client-id")
    tile = by_id(listed_on_a_server(fake_openai), provider)
    assert tile["connects_by"] == "sign_in"
    assert tile["offered"] is False


def test_the_reps_connections_are_listed_under_their_connector_with_where_they_stand(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@acme.example", name="Rowan")
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    fake_google.revoke_sign_in("rowan@example.com")
    fake_openai.reply(
        ToolCall("SearchEmailThreads", {"words": "contract", "account": "rowan@example.com"})
    )
    fake_openai.reply("Done.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find the contract")

    connectors = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}

    assert [
        (c["provider"], c["address"], c["name"], c["state"], c["problem"])
        for c in connectors["google"]["connections"]
    ] == [
        ("google", "rowan@acme.example", "Rowan", "connected", None),
        (
            "google",
            "rowan@example.com",
            "",
            "needs_reconnect",
            "Google no longer accepts Atlas's sign-in. Press Reconnect.",
        ),
    ]
    assert connectors["microsoft"]["connections"] == []
    assert connectors["slack"]["connections"] == []
    assert connectors["apollo"]["connections"] == []
    assert connectors["instantly"]["connections"] == []
    assert connectors["clay"]["connections"] == []


def a_tile(connector_id: str, connects_by: str) -> Json:
    return {
        "id": connector_id,
        "name": connector_id.title(),
        "what": "What it is for",
        "shelf": "finance",
        "connects_by": connects_by,
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "what it reads",
        "may_draft": None,
        "admin_invite": False,
        "connections": [],
    }


@pytest.mark.parametrize(
    ("connector_id", "connects_by"),
    [("instantly", "sign_in"), ("google", "key"), ("google", "sign_in_or_key")],
)
def test_the_wire_refuses_a_connector_whose_id_is_not_of_the_kind_it_connects_by(
    connector_id: str, connects_by: str
) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(ConnectorView).validate_python(a_tile(connector_id, connects_by))


@pytest.mark.parametrize(
    ("connector_id", "connects_by"),
    [("google", "sign_in"), ("instantly", "key"), ("stripe", "key"), ("stripe", "sign_in_or_key")],
)
def test_the_wire_takes_a_connector_whose_id_is_of_the_kind_it_connects_by(
    connector_id: str, connects_by: str
) -> None:
    tile = TypeAdapter(ConnectorView).validate_python(a_tile(connector_id, connects_by))

    assert (tile.id, tile.connects_by) == (connector_id, connects_by)


def test_an_app_taking_a_key_under_an_id_the_key_list_lacks_is_never_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hunter = apps.app_named("hunter")
    assert hunter is not None
    monkeypatch.setattr(apps, "APPS", (replace(hunter, connects_by="key"),))

    with pytest.raises(ValueError, match="hunter"):
        connectors()


def test_the_providers_taking_a_sign_in_or_a_key_are_those_both_lists_name() -> None:
    both = set(get_args(Provider.__value__)) & set(get_args(KeyProvider.__value__))

    assert set(get_args(SignInOrKeyProvider.__value__)) == both
