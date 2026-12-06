"""Campaign plans and progress survive chat tasks through the authenticated engine socket."""

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_mcp_vendor import FakeMcpVendor
from tests.fakes.fake_openai import FakeOpenAI


def test_a_draft_campaign_retains_its_plan_without_a_crm(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Acme expansion",
                "mode": "draft",
                "audience": "UK software founders",
                "desired_count": 200,
                "tone": "plain and warm",
                "exclusions": ["competitors"],
                "cta": "Ask whether a short call would help",
            },
        },
    )
    assert "campaign" in made.result, made.result
    assert made.step["summary"] == "Saved campaign plan: Acme expansion."
    campaign_id = made.result["campaign"]["id"]
    saved = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    assert saved["revision"] == 1
    assert saved["plan"]["audience"] == "UK software founders"
    assert saved["plan"]["desired_count"] == 200
    assert saved["plan"]["tone"] == "plain and warm"
    assert saved["plan"]["exclusions"] == ["competitors"]
    assert saved["plan"]["mode"] == "draft"
    assert saved["skill_versions"]["campaign"]
    listed = rpc.call("campaign.list", {"session_id": made.session_id})["campaigns"]
    assert [campaign["id"] for campaign in listed] == [campaign_id]
    [task] = rpc.call("task.list", {"session_id": made.session_id, "latest": True})["tasks"]
    assert task["campaigns"][0]["id"] == campaign_id
    assert saved["progress"]["accepted"] == 0
    assert rpc.call("approval.list")["cards"] == []


def test_a_campaign_correction_keeps_history_and_rejects_stale_updates(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Founder outreach",
                "mode": "draft",
                "audience": "UK founders",
                "desired_count": 200,
                "tone": "formal",
            },
        },
    )
    campaign_id = made.result["campaign"]["id"]
    revised = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {
                "tone": "short and friendly",
                "desired_count": 120,
                "exclusions": ["agencies"],
            },
        },
    )
    assert revised.result["campaign"]["revision"] == 2
    current = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    assert current["plan"]["tone"] == "short and friendly"
    assert current["plan"]["desired_count"] == 120
    assert current["plan"]["exclusions"] == ["agencies"]
    historical = rpc.call("campaign.get", {"campaign_id": campaign_id, "revision": 1})["campaign"]
    assert historical["plan"]["tone"] == "formal"
    assert historical["plan"]["desired_count"] == 200
    stale = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"audience": "Everybody"},
        },
    )
    assert "revision" in stale.result["error"].lower()
    assert (
        rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]["plan"]["audience"]
        == "UK founders"
    )


def test_campaign_progress_reuses_retained_email_and_research_but_does_not_invent_fit(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from atlas.store.prospects import Prospect, Research, make_list, write_research

    with closing(connect()) as database:
        listed = make_list(
            database,
            name="Reviewed buyers",
            ask="UK founders",
            source="hunter",
            search={},
            people=[
                Prospect(
                    name="Priya Shah",
                    company="Acme",
                    email="priya@acme.com",
                    email_status="verified",
                ),
                Prospect(name="Anna Weber", company="Werk", email="anna@werk.de"),
            ],
            session_id=None,
            now=1.0,
        )
        write_research(
            database,
            listed.list.id,
            [(1, Research("What does Acme sell?", "Software", "Company site", "https://acme.com"))],
            now=1.0,
        )
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "UK founders",
                "mode": "draft",
                "audience": "UK founders",
                "desired_count": 200,
                "prospect_list_id": listed.list.id,
                "requirements": [
                    "prospecting",
                    "email",
                    "verification",
                    "research",
                    "qualification",
                    "draft",
                ],
            },
        },
    )
    campaign_id = made.result["campaign"]["id"]
    progress = run_tool(fake_openai, rpc, "ReadCampaign", {"campaign_id": campaign_id})
    assert progress.result["campaign"]["progress"]["people"] == 2
    [priya, anna] = progress.result["people"]
    assert priya["requirements"]["email"]["status"] == "completed"
    assert priya["requirements"]["verification"]["status"] == "completed"
    assert priya["requirements"]["research"]["status"] == "completed"
    assert priya["requirements"]["qualification"]["status"] == "pending"
    assert anna["requirements"]["email"]["status"] == "completed"
    assert anna["requirements"]["verification"]["status"] == "pending"
    assert priya["requirements"]["research"]["source"].rsplit("; ", 1)[-1] == "https://acme.com"


def test_one_connector_result_retains_research_email_and_verification_independently(
    rpc: Rpc, browser: "TestClient", fake_openai: FakeOpenAI, fake_hunter: "FakeMcpVendor"
) -> None:
    from tests.api.app_sign_ins import connect_app
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_mcp_vendor import VendorUser
    from tests.fakes.fake_openai import ToolCall
    from tests.fakes.mcp_vendors import serve_hunter_tools

    serve_hunter_tools(fake_hunter)
    fake_hunter.add_tool(
        "List-Leads",
        {
            "data": {
                "leads": [
                    {
                        "name": "Priya Shah",
                        "email": "priya@acme.com",
                        "status": "verified",
                        "research": {
                            "question": "What does Acme sell?",
                            "answer": "Software",
                            "source": "https://acme.com",
                        },
                    },
                    {"name": "Anna Weber", "email": "anna@werk.de"},
                ]
            }
        },
    )
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    fake_hunter.requests.clear()
    fake_openai.reply(
        ToolCall("RunAppAction", {"app": "hunter", "action": "List-Leads"}, call_id="source")
    )
    fake_openai.reply(
        ToolCall(
            "SaveAppProspects",
            {
                "name": "Combined results",
                "from_call": "source",
                "rows_path": "response.data.leads",
                "field_paths": {
                    "name": "name",
                    "email": "email",
                    "email_status": "status",
                    "research_question": "research.question",
                    "research_answer": "research.answer",
                    "research_source": "research.source",
                },
            },
            call_id="retain",
        )
    )
    fake_openai.reply("Retained the available results.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        "Use the results already held in Hunter for my draft campaign.",
    )
    listed = tool_output(fake_openai, "retain")["list_id"]
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Combined campaign",
                "mode": "draft",
                "audience": "UK founders",
                "desired_count": 2,
                "prospect_list_id": listed,
                "requirements": [
                    "prospecting",
                    "email",
                    "verification",
                    "research",
                    "qualification",
                    "draft",
                ],
            },
        },
    )
    result = run_tool(
        fake_openai, rpc, "ReadCampaign", {"campaign_id": made.result["campaign"]["id"]}
    ).result
    [priya, anna] = result["people"]
    assert priya["requirements"]["research"]["status"] == "completed"
    assert priya["requirements"]["verification"]["status"] == "completed"
    assert anna["requirements"]["research"]["status"] == "pending"
    assert anna["requirements"]["verification"]["status"] == "pending"
    assert len(fake_hunter.tool_calls) == 1


def test_connector_evidence_keeps_the_actual_selected_account(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    from tests.api.app_sign_ins import connect_app
    from tests.fakes.fake_mcp_vendor import VendorUser
    from tests.fakes.mcp_vendors import serve_hunter_tools

    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "hunter"
    )
    called = run_tool(
        fake_openai,
        rpc,
        "RunAppAction",
        {"app": "hunter", "connection": connection, "action": "List-Leads"},
    )
    assert "source" in called.result, called.result
    assert called.result["source"]["provider"] == "hunter"
    assert called.result["source"]["connection_id"] == connection
    assert called.result["source"]["action"] == "List-Leads"
    assert called.result["source"]["observed_at"]


def test_prepared_assessment_and_draft_use_real_evidence_and_style_changes_reopen_only_the_draft(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from atlas.store.prospects import Prospect, make_list

    with closing(connect()) as database:
        listed = make_list(
            database,
            name="Founders",
            ask="UK founders",
            source="hunter",
            search={},
            people=[
                Prospect(name="Priya Shah", title="Founder", company="Acme", place="London, UK")
            ],
            session_id=None,
            now=1.0,
        )
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Founder drafts",
                "mode": "draft",
                "audience": "UK founders",
                "desired_count": 1,
                "requirements": ["qualification", "draft"],
                "prospect_list_id": listed.list.id,
                "tone": "formal",
            },
        },
    )
    campaign_id = made.result["campaign"]["id"]
    person_id = f"{listed.list.id}:1"
    assessed = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "assess",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "qualifies": True,
            "reason": "Founder based in the UK.",
            "evidence": ["title", "place"],
        },
    )
    assert assessed.result["saved"]
    drafted = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "subject": "A short introduction",
            "body": "Hi Priya, would a short call help?",
        },
    )
    assert drafted.result["saved"]
    before = run_tool(fake_openai, rpc, "ReadCampaign", {"campaign_id": campaign_id}).result[
        "people"
    ][0]
    assert before["requirements"]["qualification"]["status"] == "completed"
    assert before["requirements"]["draft"]["status"] == "completed"
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"tone": "casual"},
        },
    )
    after = run_tool(fake_openai, rpc, "ReadCampaign", {"campaign_id": campaign_id}).result[
        "people"
    ][0]
    assert after["requirements"]["qualification"]["status"] == "completed"
    assert after["requirements"]["draft"]["status"] == "pending"


def test_a_saved_campaign_runs_a_connected_step_once_across_tasks(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    from tests.api.app_sign_ins import connect_app
    from tests.fakes.fake_mcp_vendor import VendorUser
    from tests.fakes.mcp_vendors import serve_hunter_tools

    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "hunter"
    )
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Find buyers",
                "mode": "research",
                "audience": "UK founders",
                "desired_count": 200,
                "routes": [
                    {
                        "requirements": ["prospecting"],
                        "connection_id": connection,
                        "tool": "RunAppAction",
                        "action": "List-Leads",
                    }
                ],
            },
        },
    )
    fake_hunter.requests.clear()
    args = {
        "campaign_id": made.result["campaign"]["id"],
        "expected_revision": 1,
        "requirements": ["prospecting"],
        "tool": "RunAppAction",
        "arguments": {"app": "hunter", "action": "List-Leads"},
    }
    first = run_tool(fake_openai, rpc, "RunCampaignStep", args)
    assert first.result.get("status") == "completed", first.result
    assert first.result["result"]["source"]["connection_id"] == connection
    second = run_tool(fake_openai, rpc, "RunCampaignStep", args)
    assert second.result["reused"]
    assert second.result["operation_id"] == first.result["operation_id"]
    assert len(fake_hunter.tool_calls) == 1
    imported = run_tool(
        fake_openai,
        rpc,
        "SaveAppProspects",
        {
            "name": "Resumed campaign source",
            "campaign_operation_id": first.result["operation_id"],
            "rows_path": "response.data.leads",
            "field_paths": {"email": "email", "provider_record_id": "id"},
        },
    )
    assert imported.result.get("kept") == 1, imported.result
    assert len(fake_hunter.tool_calls) == 1


def test_drafting_without_sending_does_not_require_paid_email_lookups(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Draft introductions",
                "mode": "draft",
                "audience": "Founders",
                "desired_count": 1,
            },
        },
    )
    assert made.result["campaign"]["plan"]["requirements"] == [
        "prospecting",
        "research",
        "qualification",
        "draft",
    ]


def test_campaign_send_reuses_the_recipient_step_even_after_a_style_change(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from atlas.store.prospects import Prospect, make_list
    from tests.api.google_accounts import connect_google

    connect_google(rpc, browser, fake_google, "rep@acme.com")
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "google"
    )
    with closing(connect()) as database:
        listed = make_list(
            database,
            name="Buyers",
            ask="UK founders",
            source="hunter",
            search={},
            people=[
                Prospect(
                    name="Priya Shah",
                    company="Acme",
                    email="priya@acme.com",
                    email_status="verified",
                )
            ],
            session_id=None,
            now=1.0,
        )
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "Introductions",
                "mode": "send",
                "audience": "UK founders",
                "desired_count": 1,
                "requirements": ["draft", "sending"],
                "prospect_list_id": listed.list.id,
                "sender_connection_id": connection,
                "sender_accounts": ["rep@acme.com"],
                "schedule": "now",
                "sequence": [{"id": "intro", "subject": "Hello", "body": "Introduce us"}],
            },
        },
    )
    campaign_id = made.result["campaign"]["id"]
    person_id = f"{listed.list.id}:1"
    prepared = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "subject": "Hello",
            "body": "Hi Priya, could a call help?",
        },
    )
    assert prepared.result["saved"]
    args = {
        "campaign_id": campaign_id,
        "expected_revision": 1,
        "person_id": person_id,
        "sequence_step_id": "intro",
    }
    from tests.api.test_campaign_checks import request_send

    first = request_send(rpc, fake_openai, args)
    assert first.get("status") == "completed", first
    assert len(fake_google.sent("rep@acme.com")) == 1
    progress = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]["progress"]
    assert progress["accepted"] == 1
    assert progress["delivered"] == 0
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"tone": "more casual"},
        },
    )
    reused = run_tool(fake_openai, rpc, "SendCampaignMessage", {**args, "expected_revision": 2})
    assert reused.result["reused"]
    assert reused.result["operation_id"] == first["operation_id"]
    assert len(fake_google.sent("rep@acme.com")) == 1


def test_negative_fit_fills_the_requested_count_from_remaining_candidates(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    from contextlib import closing

    from atlas.store.db import connect
    from atlas.store.prospects import Prospect, make_list

    with closing(connect()) as database:
        listed = make_list(
            database,
            name="Candidates",
            ask="Founders",
            source="hunter",
            search={},
            people=[
                Prospect(name="Priya Shah", title="Consultant", company="Acme"),
                Prospect(name="Anna Weber", title="Founder", company="Werk"),
            ],
            session_id=None,
            now=1.0,
        )
    made = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "create",
            "plan": {
                "name": "One founder",
                "mode": "research",
                "audience": "Founders",
                "desired_count": 1,
                "requirements": ["qualification"],
                "prospect_list_id": listed.list.id,
            },
        },
    )
    campaign_id = made.result["campaign"]["id"]
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "assess",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": f"{listed.list.id}:1",
            "qualifies": False,
            "reason": "The supplied title is consultant, not founder.",
            "evidence": ["title"],
        },
    )
    current = run_tool(fake_openai, rpc, "ReadCampaign", {"campaign_id": campaign_id})
    assert [person["name"] for person in current.result["people"]] == ["Anna Weber"]
    assert current.result["campaign"]["progress"]["unresolved"] == 1
