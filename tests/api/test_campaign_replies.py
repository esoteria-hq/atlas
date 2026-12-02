"""Retained campaign replies ground triage and private drafts without granting another send."""

import base64

from tests.api.rpc import Rpc
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.api.test_campaign_checks import request_send
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail


def test_reply_triage_requires_actual_quote_and_a_response_is_only_a_draft(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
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
    thread_id = checked.result["events"][0]["thread_id"]
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread_id,
            sender="Priya <priya@acme.com>",
            to="Rep <rep@acme.com>",
            subject="Re: Hello",
            text="Interested. Can you explain what Atlas does?",
            received=2_000_000_000_000,
        )
    )
    replied = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    event = next(event for event in replied.result["events"] if event["kind"] == "reply")
    invented = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "triage",
            "campaign_id": campaign_id,
            "event_id": event["id"],
            "category": "opt_out",
            "quote": "Please unsubscribe me",
            "reason": "They asked to unsubscribe",
        },
    )
    assert "quote" in invented.result["error"].lower()
    triaged = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "triage",
            "campaign_id": campaign_id,
            "event_id": event["id"],
            "category": "positive",
            "quote": "Interested.",
            "reason": "They want an explanation",
        },
    )
    assert triaged.result.get("saved") is True, triaged.result
    draft = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "event_id": event["id"],
            "subject": "Re: Hello",
            "body": (
                "Atlas helps reps prepare and run work with connected tools. What "
                "would help you most?"
            ),
        },
    )
    assert draft.result["draft"]["thread_id"] == thread_id
    assert draft.result["draft"]["to"] == "priya@acme.com"
    assert draft.result["draft"]["source_quote"] == "Interested."
    assert len(fake_google.sent("rep@acme.com")) == 1
    assert_current_reply_voice(rpc, fake_openai, campaign_id, event["id"])


def assert_current_reply_voice(
    rpc: Rpc, fake_openai: FakeOpenAI, campaign_id: str, event_id: str
) -> None:
    current = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    stopped = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "campaign_id": campaign_id,
            "expected_revision": current["revision"],
            "action": "stop",
        },
    )
    assert stopped.result["campaign"]["status"] == "stopped"
    content = (
        "---\nname: reply-handling\ndescription: Personal replies\n---\nUse brief friendly replies."
    )
    rpc.call("skill.import", {"files": {"SKILL.md": base64.b64encode(content.encode()).decode()}})
    read = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignReply",
        {
            "action": "read",
            "campaign_id": campaign_id,
            "event_id": event_id,
        },
    )
    assert read.result["draft_stale"] is True
    assert read.result["draft"] is None
