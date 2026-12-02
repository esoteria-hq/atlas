"""Actual transcript and CRM evidence precede private outcome maintenance."""

import json
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.proactive.event_messages import FRESH_READ
from atlas.store.rolodex_pages import Change, write
from tests.api.google_accounts import connect_microsoft
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import on_its_item
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_graph_events import ROUTE, SECRET
from tests.api.test_graph_mail_catchup import bind
from tests.api.test_proactive_card_recovery import finished
from tests.api.test_ws_hubspot_connections import connect_hubspot
from tests.fakes.clock import MovableClock
from tests.fakes.fake_hubspot import FakeHubSpot, HubSpotUser
from tests.fakes.fake_microsoft import FakeMicrosoft, OutlookMail
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.hubspot_crm import contact


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def seed_sources(
    fake_microsoft: FakeMicrosoft, fake_hubspot: FakeHubSpot, clock: MovableClock, account: str
) -> str:
    fake_hubspot.crm.add(
        contact(
            "casey",
            "casey@acme.com",
            first="Casey",
            title="Procurement approver",
            owner="301",
            modified=clock() - timedelta(days=10),
        )
    )
    # Casey's Rolodex page, as a reading wrote it from the CRM.
    write(
        [
            Change(
                "people/casey.md",
                "---\nkind: person\nname: Casey\nhandles: [casey@acme.com]\n"
                "title: Procurement approver\nupdated: 2026-10-09\n---\n\n# Casey\n"
                "\nUncertainties: none.\n",
            )
        ],
        by="atlas",
        why="reading",
    )
    transcript = "/me/onlineMeetings/customer-meeting/transcripts/tx-one/content"
    fake_microsoft.answer_text(
        transcript,
        (
            "WEBVTT\n\n00:00:01.000 --> 00:00:06.000\nCasey: I approve the pilot scope. "
            "Prepare a proposal for review; no price or commitment yet."
        ),
    )
    bind(account)
    fake_microsoft.mailbox("rep@contoso.com").add(
        OutlookMail(
            "proposal-request",
            "proposal-thread",
            "coordinator@acme.com",
            "Pilot discovery follow-up",
            text=(
                "Check customer-meeting transcript tx-one and Casey's current CRM role "
                "before preparing the pilot proposal. Casey is casey@acme.com."
            ),
            received=clock().isoformat(),
        )
    )
    return transcript


def prepare(model: FakeOpenAI, account: str, clock: MovableClock) -> None:
    model.reply(
        ToolCall(
            "RunMicrosoftMethod",
            {
                "method": "me.onlineMeetings.GetTranscriptsContent",
                "parameters": {
                    "onlineMeeting-id": "customer-meeting",
                    "callTranscript-id": "tx-one",
                },
            },
        )
    )
    model.reply(ToolCall("SearchRolodex", {"words": "Casey"}))
    model.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "acme-pilot",
                    "text": "Complete Acme pilot proposal and acceptance.",
                    "done_when": "Acme accepts the prepared pilot proposal.",
                    "next": "Prepare the proposal for the rep's review.",
                    "waiting_on": "user",
                    "check_at": clock().timestamp() + 86400,
                    "evidence": "Actual scope approval and current CRM approver role are verified.",
                    "source_refs": [
                        {
                            "source": "mail.thread",
                            "connection_id": account,
                            "resource": "proposal-thread",
                        }
                    ],
                }
            ),
        )
    )
    model.reply(
        ToolCall(
            "PublishResultCard",
            on_its_item(
                {
                    "title": "Pilot proposal inputs ready",
                    "text": (
                        "Casey approved scope and is the current procurement approver. "
                        "Prepare the proposal; amount and acceptance remain unknown."
                    ),
                    "category": "grow",
                    "reason": (
                        "This prepares a potential customer opportunity; no revenue is realized."
                    ),
                }
            ),
        )
    )


def test_email_investigation_reads_actual_transcript_and_the_rolodex_before_maintaining_the_outcome(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_hubspot: FakeHubSpot,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("Empty Outlook assessed quietly.")
    account = connect_microsoft(rpc, browser, fake_microsoft, "rep@contoso.com")
    wait_calls(rpc, fake_openai, 1)
    fake_openai.reply("Empty CRM assessed quietly.")
    connect_hubspot(rpc, browser, fake_hubspot, HubSpotUser("301", 9001, "rep@contoso.com"))
    wait_calls(rpc, fake_openai, 2)
    transcript = seed_sources(fake_microsoft, fake_hubspot, clock, account)
    prepare(fake_openai, account, clock)
    response = browser.post(
        "/events/graph/" + ROUTE,
        json={
            "value": [
                {
                    "subscriptionId": "sub-mail",
                    "clientState": SECRET,
                    "tenantId": "tenant-one",
                    "changeType": "created",
                    "resource": "me/messages/proposal-request",
                    "resourceData": {"id": "proposal-request", "@odata.etag": "v1"},
                }
            ]
        },
    )
    assert response.status_code == 202
    wait_calls(rpc, fake_openai, 6)
    card = finished(rpc, rpc.call("execution.list")["cards"][0]["id"])
    assert (
        card["category"] == "grow"
        and "amount and acceptance remain unknown" in card["communication"]
    )
    assert fake_microsoft.calls(transcript)
    initial_input = str(fake_openai.requests[2]["input"])
    assert "Check customer-meeting transcript tx-one" in initial_input
    assert FRESH_READ in initial_input
    before_items = str(fake_openai.requests[4]["input"])
    assert "I approve the pilot scope" in before_items and "Procurement approver" in before_items
    output = next(
        json.loads(value["output"])
        for value in reversed(fake_openai.requests[5]["input"])
        if value.get("type") == "function_call_output"
    )
    assert output["item"]["status"] == "open" and output["item"]["waiting_on"] == "user"
    assert fake_microsoft.mailbox("rep@contoso.com").sent == [] and fake_hubspot.writes == []
