"""Requested Stacked work waits on its exact card to spend credits or launch, runs once, and
keeps out the people the user left out."""

import pytest
from fastapi.testclient import TestClient

from tests.api.app_sign_ins import connect_app
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_apollo import FakeApollo
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_rest_vendor import FakeRestVendor
from tests.fakes.mcp_vendors import serve_hunter_tools
from tests.left_out_pages import left_out, person


def sent(hunter: FakeMcpVendor) -> list[tuple[str, Json]]:
    """Each call Hunter was sent but the free read that names a sequence for its card."""
    return [(name, arguments) for name, arguments in hunter.tool_calls if name != "Get-Sequence"]


def test_requested_credit_lookup_waits_for_the_users_click(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    fake_hunter.charge("Email-Finder", 1)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    fake_hunter.requests.clear()
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hunter",
                "action": "Email-Finder",
                "arguments": {"domain": "acme.com", "full_name": "Priya Shah"},
            },
            call_id="review-lookup",
        )
    )
    fake_openai.reply("The credit lookup is ready for review.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        "Find Priya Shah's work email at acme.com using my Hunter credits.",
    )
    assert fake_hunter.credits == 2380
    assert not any(name == "Email-Finder" for name, _ in fake_hunter.tool_calls)
    [card] = rpc.call("approval.list")["cards"]
    assert card["kind"] == "credits.spend"
    assert card["id"] == tool_output(fake_openai, "review-lookup")["approval_id"]
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert [args for name, args in fake_hunter.tool_calls if name == "Email-Finder"] == [
        {"domain": "acme.com", "full_name": "Priya Shah"}
    ]
    assert fake_hunter.credits == 2379


@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        ("Start-Sequence", {"id": "42"}),
        ("Add-Sequence-Recipients", {"id": "42", "emails": ["priya@acme.com"]}),
    ],
)
def test_requested_sequence_launch_and_enrollment_wait_for_their_exact_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_hunter: FakeMcpVendor,
    action: str,
    arguments: dict[str, str | list[str]],
) -> None:
    serve_hunter_tools(fake_hunter)
    fake_hunter.add_tool(
        "Add-Sequence-Recipients",
        {"data": {"added": 1}},
        input_schema={
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "emails": {"type": "array", "items": {"type": "string"}},
            },
        },
    )
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    fake_hunter.requests.clear()
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "hunter", "action": action, "arguments": arguments},
            call_id="start",
        )
    )
    fake_openai.reply("The launch is ready for review.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        "Run this Hunter sequence action: " + action + " " + str(arguments),
    )
    assert sent(fake_hunter) == []
    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == tool_output(fake_openai, "start")["approval_id"]
    assert card["kind"] == "app.launch"
    assert card["status"] == "pending"
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert sent(fake_hunter) == [(action, arguments)]
    assert rpc.call("approval.list")["cards"] == []


def test_repeated_paid_call_in_one_task_does_not_spend_twice(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    fake_hunter.charge("Email-Finder", 1)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    args = {
        "app": "hunter",
        "action": "Email-Finder",
        "arguments": {"domain": "acme.com", "full_name": "Priya Shah"},
    }
    fake_openai.reply(
        ToolCall("RunAppAction", args, call_id="first"),
        ToolCall("RunAppAction", args, call_id="duplicate"),
    )
    fake_openai.reply("Found it once.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find Priya's work email using Hunter.")
    # A spend waits on its card in this chat: nothing else starts (`auto_review_gate.locked`).
    assert "nothing new may start yet" in tool_output(fake_openai, "duplicate")["error"]
    [card] = rpc.call("approval.list")["cards"]
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert fake_hunter.credits == 2379


def test_uncertain_vendor_lookup_is_not_retried_or_claimed_complete(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    fake_hunter.charge("Email-Finder", 1)
    fake_hunter.fail_on_its_side("Email-Finder")
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hunter",
                "action": "Email-Finder",
                "arguments": {"domain": "acme.com", "full_name": "Priya Shah"},
            },
            call_id="uncertain",
        )
    )
    fake_openai.reply("The lookup is ready for review.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find Priya's email using Hunter.")
    [card] = rpc.call("approval.list")["cards"]
    decide(rpc, card, "approve")
    settled = updates_until_settled(rpc)[-1]
    assert settled["status"] == "unknown"
    assert "can't tell" in settled["problem"].lower()
    assert len([name for name, _ in fake_hunter.tool_calls if name == "Email-Finder"]) == 1
    assert fake_hunter.credits == 2379


def test_sequence_with_uninspectable_recipients_cannot_bypass_current_exclusions(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    left_out("priya@acme.com", by="user", name="Priya")
    fake_hunter.requests.clear()
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {"app": "hunter", "action": "Start-Sequence", "arguments": {"id": "42"}},
            call_id="start",
        )
    )
    fake_openai.reply("Recipient coverage must be resolved first.")
    rpc.submit(rpc.call("session.create")["session_id"], "Start my Hunter sequence 42.")
    assert "left out" in tool_output(fake_openai, "start")["error"]
    assert sent(fake_hunter) == []


def test_authoritative_rolodex_exclusion_removes_a_person_from_a_prospect_list(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_apollo: FakeApollo
) -> None:
    from tests.api.apollo_chat import connect_apollo
    from tests.fakes.fake_apollo import ApolloPerson, ApolloUser

    user = ApolloUser("rep", "rep@acme.com", name="Rep", team_id="acme")
    fake_apollo.add_people(
        ApolloPerson(
            person_id="anna",
            first_name="Anna",
            last_name="Weber",
            company="Werk",
            domain="werk.de",
            title="Head of Sales",
            employees=100,
        )
    )
    connect_apollo(rpc, browser, fake_apollo, user)
    person("Anna Weber", "anna@werk.de", company="Werk")
    left_out("anna@werk.de", by="user")
    found = run_tool(
        fake_openai,
        rpc,
        "FindApolloProspects",
        {"name": "People", "ask": "Find Anna at Werk", "company_domains": ["werk.de"]},
    ).result
    assert found["left_out"] == 1


def test_a_connected_alternative_creates_a_retained_prospect_list_without_apollo(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    fake_hunter.add_tool(
        "List-Leads",
        {
            "data": {
                "leads": [
                    {"id": 7, "name": "Priya Shah", "email": "priya@acme.com", "company": "Acme"}
                ]
            }
        },
    )
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    fake_openai.reply(
        ToolCall("RunAppAction", {"app": "hunter", "action": "List-Leads"}, call_id="source"),
        ToolCall(
            "SaveAppProspects",
            {
                "name": "Hunter matches",
                "from_call": "source",
                "rows_path": "response.data.leads",
                "field_paths": {
                    "name": "name",
                    "email": "email",
                    "company": "company",
                    "provider_record_id": "id",
                },
            },
            call_id="retain",
        ),
    )
    fake_openai.reply(ToolCall("ReadProspectList", {"list": "Hunter matches"}, call_id="read"))
    fake_openai.reply("Retained the Hunter results.")
    rpc.submit(
        rpc.call("session.create")["session_id"], "Use my Hunter leads to create a prospect list."
    )
    result = tool_output(fake_openai, "read")
    assert result["source"] == "hunter"
    assert result["rows"][0]["provider_record_id"] == "7"
    assert result["rows"][0]["email"] == "priya@acme.com"
    assert result["kept"] == 1
    assert rpc.call("rolodex.pages")["pages"] == []


def test_apollo_email_presence_does_not_invent_verification(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_apollo: FakeApollo
) -> None:
    from tests.api.apollo_chat import connect_apollo
    from tests.fakes.fake_apollo import ApolloPerson, ApolloUser

    fake_apollo.add_people(
        ApolloPerson(
            person_id="anna",
            first_name="Anna",
            last_name="Weber",
            company="Werk",
            domain="werk.de",
            title="Head of Sales",
            employees=100,
        )
    )
    fake_apollo.answer(
        "apollo_people_bulk_match", {"matches": [{"id": "anna", "email": "anna@werk.de"}]}
    )
    connect_apollo(
        rpc, browser, fake_apollo, ApolloUser("rep", "rep@acme.com", name="Rep", team_id="acme")
    )
    fake_openai.reply(
        ToolCall(
            "FindApolloProspects", {"name": "Werk", "company_domains": ["werk.de"]}, call_id="find"
        )
    )
    fake_openai.reply(ToolCall("FindApolloEmails", {"list": "Werk"}, call_id="enrich"))
    fake_openai.reply("Getting Anna's email is ready for review.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        "Find Anna's email at Werk using my Apollo credits.",
    )
    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == tool_output(fake_openai, "enrich")["approval_id"]
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    rpc.settle_review_turns()
    result = run_tool(fake_openai, rpc, "ReadProspectList", {"list": "Werk"}).result
    assert result["rows"][0]["email_status"] == "unverified"


def test_requested_native_campaign_draft_waits_for_its_card_and_stays_paused(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_hunter: FakeMcpVendor,
    fake_instantly: FakeInstantly,
) -> None:
    from atlas import config
    from tests.api.instantly_chat import ACME_KEY, connect_instantly

    config.save_rep_timezone("Europe/Berlin")
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    fake_instantly.add_account("ws-acme", "rep@acme-mail.com")
    connect_instantly(rpc, fake_instantly)
    serve_hunter_tools(fake_hunter)
    fake_hunter.add_tool(
        "List-Leads",
        {
            "data": {
                "leads": [
                    {"id": 7, "name": "Priya Shah", "email": "priya@acme.com", "status": "verified"}
                ]
            }
        },
    )
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    fake_openai.reply(
        ToolCall("RunAppAction", {"app": "hunter", "action": "List-Leads"}, call_id="source"),
        ToolCall(
            "SaveAppProspects",
            {
                "name": "Buyers",
                "from_call": "source",
                "rows_path": "response.data.leads",
                "field_paths": {"name": "name", "email": "email", "email_status": "status"},
            },
            call_id="retain",
        ),
    )
    fake_openai.reply(
        ToolCall(
            "CreateInstantlyCampaign",
            {
                "list": "Buyers",
                "name": "Introductions",
                "sequence": [{"subject": "Hello", "body": "Hello {{firstName}}"}],
                "sending_accounts": ["rep@acme-mail.com"],
            },
            call_id="draft",
        )
    )
    fake_openai.reply("Created the paused campaign.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        "Create a paused Instantly introduction campaign from my Hunter leads, "
        "sending as rep@acme-mail.com.",
    )
    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == tool_output(fake_openai, "draft")["approval_id"]
    assert not any(r.method == "POST" for r in fake_instantly.requests)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert any(
        r.path == "/api/v2/campaigns" and r.method == "POST" for r in fake_instantly.requests
    )
    assert not any(r.path.endswith("/activate") for r in fake_instantly.requests)


def test_provider_display_name_alias_cannot_repeat_a_paid_effect(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    fake_hunter.charge("Email-Finder", 1)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    args = {
        "app": "Hunter",
        "action": "Email-Finder",
        "arguments": {"domain": "acme.com", "full_name": "Priya Shah"},
    }
    fake_openai.reply(
        ToolCall("RunAppAction", args, call_id="first"),
        ToolCall("RunAppAction", {**args, "app": "hunter"}, call_id="alias"),
    )
    fake_openai.reply("Found the requested email once.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find Priya's email once using Hunter.")
    assert "nothing new may start yet" in tool_output(fake_openai, "alias")["error"]
    [card] = rpc.call("approval.list")["cards"]
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert fake_hunter.credits == 2379


def test_paid_lookup_does_not_spend_on_an_excluded_person(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    fake_hunter.charge("Email-Finder", 1)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    left_out("priya@acme.com", by="user", name="Priya Shah")
    fake_hunter.requests.clear()
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hunter",
                "action": "Email-Finder",
                "arguments": {"domain": "acme.com", "full_name": "Priya Shah"},
            },
            call_id="excluded",
        )
    )
    fake_openai.reply("This person is excluded.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find Priya's email using Hunter.")
    assert "exclusion" in tool_output(fake_openai, "excluded")["error"].lower()
    assert not any(name == "Email-Finder" for name, _ in fake_hunter.tool_calls)
    assert fake_hunter.credits == 2380


@pytest.mark.parametrize("name_only", [False, True])
def test_legacy_exclusion_also_blocks_a_generic_sequence_enrollment(
    name_only: bool,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_hunter: FakeMcpVendor,
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from atlas.store.left_out import leave_out

    serve_hunter_tools(fake_hunter)
    fake_hunter.add_tool(
        "Add-Sequence-Recipients",
        {"data": {"added": 1}},
        input_schema={
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "emails": {"type": "array", "items": {"type": "string"}},
            },
        },
    )
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    with closing(connect()) as database:
        leave_out(
            database,
            email="" if name_only else "priya@acme.com",
            name="Priya Shah",
            company="Acme",
            now=2.0,
        )
    fake_hunter.requests.clear()
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hunter",
                "action": "Add-Sequence-Recipients",
                "arguments": {"id": 42, "emails": ["priya@acme.com"]},
            },
            call_id="excluded",
        )
    )
    fake_openai.reply("This person is excluded.")
    rpc.submit(rpc.call("session.create")["session_id"], "Add Priya to Hunter sequence 42.")
    assert "exclusion" in tool_output(fake_openai, "excluded")["error"].lower()
    assert sent(fake_hunter) == []


@pytest.mark.parametrize(
    ("action", "arguments"),
    [
        ("emailSearch", {"firstname": "Priya", "lastname": "Shah", "domainOrCompany": "acme.com"}),
        (
            "findProfileUrl",
            {"firstname": "Priya", "lastname": "Shah", "companyOrDomain": "acme.com"},
        ),
        (
            "startBulkSearch",
            {"name": "Buyers", "task": "email-search", "data": [["Priya", "Shah", "acme.com"]]},
        ),
        ("reverseEmailLookups", {"data": ["priya@acme.com", "another@acme.com"]}),
    ],
)
@pytest.mark.parametrize("name_only", [False, True])
def test_alternative_paid_identity_schemas_cannot_bypass_exclusions(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_api_apps: dict[str, "FakeRestVendor"],
    action: str,
    arguments: dict[str, object],
    name_only: bool,
) -> None:
    fake = fake_api_apps["icypeas"]
    fake.give_key("icy-test-key", VendorUser("rep@acme.com", name="Rep", team="1001"))
    rpc.call("connection.add_key", {"connector": "icypeas", "key": "icy-test-key", "settings": {}})
    fake.calls.clear()
    if name_only:
        from contextlib import closing

        from atlas.store.db import connect
        from atlas.store.left_out import leave_out

        with closing(connect()) as database:
            leave_out(database, name="Priya Shah", company="Acme", now=2.0)
    else:
        left_out("priya@acme.com", by="user", name="Priya Shah")
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "icypeas",
                "action": action,
                "arguments": arguments,
            },
            call_id="excluded",
        )
    )
    fake_openai.reply("This person is excluded.")
    rpc.submit(rpc.call("session.create")["session_id"], "Find Priya's profile using my Icypeas.")
    assert "exclusion" in tool_output(fake_openai, "excluded")["error"].lower()
    assert fake.called(action) == []


def test_one_known_email_cannot_establish_exclusion_coverage_for_a_whole_paid_batch(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_api_apps: dict[str, FakeRestVendor]
) -> None:
    fake = fake_api_apps["icypeas"]
    fake.give_key("icy-test-key", VendorUser("rep@acme.com", name="Rep", team="1001"))
    rpc.call("connection.add_key", {"connector": "icypeas", "key": "icy-test-key", "settings": {}})
    fake.calls.clear()
    left_out("priya@acme.com", by="user", name="Priya Shah")
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "icypeas",
                "action": "reverseEmailLookups",
                "arguments": {"data": ["eligible@acme.com", "unresolved-identity"]},
            },
            call_id="unresolved",
        )
    )
    fake_openai.reply("Resolve the other identity before spending.")
    rpc.submit(rpc.call("session.create")["session_id"], "Use Icypeas to look up these buyers.")
    assert "exclusion" in tool_output(fake_openai, "unresolved")["error"].lower()
    assert fake.called("reverseEmailLookups") == []


@pytest.mark.parametrize("action", ["New-Lookup", "Person-Enrichment"])
def test_targeted_mcp_batch_cannot_use_one_identity_to_cover_unresolved_records(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor, action: str
) -> None:
    serve_hunter_tools(fake_hunter)
    fake_hunter.add_tool(
        action,
        {"data": {"found": True}},
        input_schema={
            "type": "object",
            "properties": {"records": {"type": "array", "items": {"type": "object"}}},
        },
    )
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    left_out("priya@acme.com", by="user", name="Priya Shah")
    fake_hunter.requests.clear()
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "hunter",
                "action": action,
                "arguments": {
                    "records": [
                        {"email": "eligible@acme.com"},
                        {"profile": "https://www.linkedin.com/in/unresolved"},
                    ]
                },
            },
            call_id="unresolved",
        )
    )
    fake_openai.reply("This operation has no checkable targeted schema.")
    rpc.submit(rpc.call("session.create")["session_id"], "Use my Hunter to look up these buyers.")
    assert "exclusion" in tool_output(fake_openai, "unresolved")["error"].lower()
    assert not any(name == action for name, _ in fake_hunter.tool_calls)


@pytest.mark.parametrize("action", ["findUrls", "scrapeMany"])
def test_company_only_lookup_remains_available_when_an_unrelated_person_is_excluded(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_api_apps: dict[str, FakeRestVendor], action: str
) -> None:
    fake = fake_api_apps["icypeas"]
    fake.give_key("icy-test-key", VendorUser("rep@acme.com", name="Rep", team="1001"))
    rpc.call("connection.add_key", {"connector": "icypeas", "key": "icy-test-key", "settings": {}})
    fake.calls.clear()
    left_out("priya@acme.com", by="user", name="Priya Shah")
    data = (
        [{"companyOrDomain": "another.com"}]
        if action == "findUrls"
        else ["https://www.linkedin.com/company/another"]
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": "icypeas",
                "action": action,
                "arguments": {"type": "company", "data": data},
            },
            call_id="company",
        )
    )
    fake_openai.reply("Read the requested company information.")
    rpc.submit(rpc.call("session.create")["session_id"], "Research these companies using Icypeas.")
    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == tool_output(fake_openai, "company")["approval_id"]
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake.called(action)) == 1
