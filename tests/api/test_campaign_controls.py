"""Campaign controls fence remaining work independently of plan corrections or another chat."""

import pytest

from tests.api.rpc import Rpc
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.api.test_campaign_checks import request_send
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI


@pytest.mark.parametrize(
    "provider", ["instantly", "Instantly", " INSTANTLY ", "HubSpot", "Salesforce"]
)
def test_native_api_display_names_cannot_bypass_campaign_dispatch(
    provider: str,
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    campaign_id, person_id = campaign_mailbox
    fake_openai.reply(
        ToolCall(
            "UpdateCampaignPerson",
            {
                "action": "draft",
                "campaign_id": campaign_id,
                "expected_revision": 1,
                "person_id": person_id,
                "sequence_step_id": "intro",
                "subject": "Hello",
                "body": "Could a call help?",
            },
            call_id="prepare",
        )
    )
    fake_openai.reply(
        ToolCall(
            "RunAppAction",
            {
                "app": provider,
                "action": "activateCampaign",
                "arguments": {"parameters": {"id": "outside"}},
            },
            call_id="direct-api",
        )
    )
    fake_openai.reply("Kept the campaign dispatcher.")
    rpc.submit(rpc.call("session.create")["session_id"], "Prepare this saved campaign")
    assert "cannot bypass" in tool_output(fake_openai, "direct-api")["error"]


@pytest.mark.parametrize("action", ["pause", "stop"])
def test_campaign_control_fences_sending_and_preserves_history(
    action: str,
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    campaign_id, person_id = campaign_mailbox
    controlled = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {"campaign_id": campaign_id, "expected_revision": 1, "action": action},
    )
    assert (
        controlled.result.get("campaign", {}).get("status")
        == {"pause": "paused", "stop": "stopped"}[action]
    ), controlled.result
    assert controlled.result["campaign"]["revision"] == 2
    blocked = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert "paused" in blocked["error"] or "stopped" in blocked["error"]
    assert fake_google.sent("rep@acme.com") == []
    resumed = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {"campaign_id": campaign_id, "expected_revision": 2, "action": "resume"},
    )
    if action == "pause":
        assert resumed.result["campaign"]["revision"] == 3
        assert resumed.result["campaign"]["status"] == "running"
        sent = request_send(
            rpc,
            fake_openai,
            {
                "campaign_id": campaign_id,
                "expected_revision": 3,
                "person_id": person_id,
                "sequence_step_id": "intro",
            },
        )
        assert sent["status"] == "completed"
        assert len(fake_google.sent("rep@acme.com")) == 1
    else:
        assert "stopped" in resumed.result["error"]
    history = rpc.call("campaign.get", {"campaign_id": campaign_id, "revision": 1})["campaign"]
    assert history["plan"]["name"] == "Founder sequence"


def test_a_pending_campaign_receipt_cannot_execute_after_the_plan_is_paused(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    from tests.api.rpc import RpcError
    from tests.fakes.fake_openai import ToolCall

    campaign_id, person_id = campaign_mailbox
    fake_openai.reply(
        ToolCall(
            "SendCampaignMessage",
            {
                "campaign_id": campaign_id,
                "expected_revision": 1,
                "person_id": person_id,
                "sequence_step_id": "intro",
            },
        )
    )
    rpc.submit(rpc.call("session.create")["session_id"], "Send this saved campaign introduction.")
    [card] = rpc.call("approval.list")["cards"]
    assert card["status"] == "pending"
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {"campaign_id": campaign_id, "expected_revision": 1, "action": "pause"},
    )
    with pytest.raises(RpcError, match="changed|paused"):
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve", "edits": {}})
    assert fake_google.sent("rep@acme.com") == []


def test_raw_email_tool_cannot_bypass_a_saved_campaign_in_the_same_task(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    from tests.api.tool_runs import tool_output
    from tests.fakes.fake_openai import ToolCall

    campaign_id, person_id = campaign_mailbox
    fake_openai.reply(
        ToolCall(
            "UpdateCampaignPerson",
            {
                "action": "draft",
                "campaign_id": campaign_id,
                "expected_revision": 1,
                "person_id": person_id,
                "sequence_step_id": "intro",
                "subject": "Hello",
                "body": "Hi Priya, could a call help?",
            },
            call_id="prepare",
        )
    )
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": "rep@acme.com",
                "to": ["outside@other.com"],
                "subject": "Hello",
                "body": "A different recipient",
            },
            call_id="bypass",
        )
    )
    fake_openai.reply("Kept the saved campaign boundaries.")
    rpc.submit(rpc.call("session.create")["session_id"], "Prepare and send this saved campaign.")
    assert "cannot bypass" in tool_output(fake_openai, "bypass")["error"]
    assert fake_google.sent("rep@acme.com") == []


def test_mailbox_sending_window_is_enforced_in_its_timezone(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    campaign_id, person_id = campaign_mailbox
    revised = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "changes": {
                "send_window": {
                    "days": ["fri"],
                    "start": "09:00",
                    "end": "10:00",
                    "timezone": "UTC",
                    "daily_limit": 1,
                }
            },
        },
    )
    assert revised.result["campaign"]["revision"] == 2
    refused = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert "sending window" in refused["error"]
    assert fake_google.sent("rep@acme.com") == []
