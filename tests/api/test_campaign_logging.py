"""Requested campaign logging reuses actual contacts and receipts without repeating a send."""

from tests.api.campaign_sending_cases import requested
from tests.api.rpc import Rpc
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.api.test_campaign_checks import request_send
from tests.api.tool_runs import run_tool, tool_output
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.crm_week.pipedrive import connect_pipedrive
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_pipedrive import FakePipedrive
from tests.tools.crm_cards import seed_pages


def test_requested_logging_reuses_the_existing_crm_person_and_one_event_receipt(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
) -> None:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    seed_pages(fake_hubspot)
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "hubspot"
    )
    campaign_id, person_id = campaign_mailbox
    request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    event_id = next(e["id"] for e in checked.result["events"] if e["kind"] == "sent")
    args = {"campaign_id": campaign_id, "event_id": event_id, "connection_id": connection}
    fake_openai.reply(ToolCall("CreateCampaignCrmNote", args, call_id="log"))
    fake_openai.reply("Recorded the actual campaign send.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        "Record the actual founder campaign send against Priya's existing record in my HubSpot.",
    )
    logged = tool_output(fake_openai, "log")
    assert logged.get("status") == "completed", logged
    notes = [write for write in fake_hubspot.writes if write.url.path.endswith("/notes")]
    assert len(notes) == 1
    assert "Founder sequence" in notes[0].body["properties"]["hs_note_body"]
    assert notes[0].body["associations"][0]["to"]["id"] == "5512"
    repeated = run_tool(fake_openai, rpc, "CreateCampaignCrmNote", args)
    assert repeated.result["reused"] is True
    assert repeated.result["operation_id"] == logged["operation_id"]
    assert len([write for write in fake_hubspot.writes if write.url.path.endswith("/notes")]) == 1
    assert len(fake_google.sent("rep@acme.com")) == 1


def test_logging_retry_refuses_an_unknown_operation(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    refused = run_tool(
        fake_openai, rpc, "RetryCampaignCrmNote", {"operation_id": "no-such-operation"}
    )
    assert "retained failed" in refused.result["error"]


def test_confirmed_failed_logging_can_retry_once_without_another_send(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
) -> None:
    from tests.api.campaign_sending_cases import requested

    fake_hubspot.crm.add(*MAYAS_RECORDS)
    seed_pages(fake_hubspot)
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "hubspot"
    )
    campaign_id, person_id = campaign_mailbox
    request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    event_id = next(event["id"] for event in checked.result["events"] if event["kind"] == "sent")
    fake_hubspot.refuse_changes("The CRM currently refuses this note.")
    failed = requested(
        fake_openai,
        rpc,
        "CreateCampaignCrmNote",
        {"campaign_id": campaign_id, "event_id": event_id, "connection_id": connection},
    )
    assert failed["status"] == "failed", failed
    assert failed["error"]
    fake_hubspot.allow_changes()
    retried = requested(
        fake_openai, rpc, "RetryCampaignCrmNote", {"operation_id": failed["operation_id"]}
    )
    assert retried["status"] == "completed", retried
    assert retried["operation_id"] != failed["operation_id"]
    before = len(fake_hubspot.writes)
    repeated = requested(
        fake_openai, rpc, "RetryCampaignCrmNote", {"operation_id": failed["operation_id"]}
    )
    assert repeated["reused"] is True
    assert len(fake_hubspot.writes) == before
    assert len(fake_google.sent("rep@acme.com")) == 1


def test_logging_follows_the_campaigns_crm_selection(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    fake_pipedrive: FakePipedrive,
    clock: MovableClock,
) -> None:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    seed_pages(fake_hubspot)
    hubspot = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "hubspot"
    )
    pipedrive = connect_pipedrive(fake_pipedrive)
    campaign_id, person_id = campaign_mailbox
    requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {"crm_connection_id": hubspot},
        },
    )
    sent = requested(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert sent["status"] == "completed", sent
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    event_id = next(e["id"] for e in checked.result["events"] if e["kind"] == "sent")
    elsewhere = run_tool(
        fake_openai,
        rpc,
        "CreateCampaignCrmNote",
        {"campaign_id": campaign_id, "event_id": event_id, "connection_id": pipedrive},
    )
    assert "selected CRM" in elsewhere.result["error"]
    selected = run_tool(
        fake_openai,
        rpc,
        "CreateCampaignCrmNote",
        {"campaign_id": campaign_id, "event_id": event_id},
    )
    assert selected.result.get("reused") is True, selected.result
    requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "changes": {"crm_sync": False, "crm_connection_id": ""},
        },
    )
    off = run_tool(
        fake_openai,
        rpc,
        "CreateCampaignCrmNote",
        {"campaign_id": campaign_id, "event_id": event_id, "connection_id": hubspot},
    )
    assert "turned off" in off.result["error"]
    assert not [r for r in fake_pipedrive.requests if r.method == "POST"]
