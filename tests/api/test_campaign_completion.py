"""A campaign with no outreach left is finished, so its task stops offering to stop it."""

from typing import Any

from tests.api.campaign_sending_cases import requested
from tests.api.rpc import Rpc
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.api.test_campaign_checks import request_send
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.google_data import Mail


def _status(rpc: Rpc, campaign_id: str) -> str:
    return str(rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]["status"])


def _step(campaign_id: str, person_id: str, step: str) -> dict[str, Any]:
    return {
        "campaign_id": campaign_id,
        "expected_revision": 1,
        "person_id": person_id,
        "sequence_step_id": step,
    }


def _intro_sent_and_seen(
    campaign_id: str, person_id: str, rpc: Rpc, fake_openai: FakeOpenAI
) -> str:
    sent = request_send(rpc, fake_openai, _step(campaign_id, person_id, "intro"))
    assert sent.get("status") == "completed", sent
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    return str(checked.result["events"][0]["thread_id"])


def test_a_campaign_whose_every_email_went_out_is_finished(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    _intro_sent_and_seen(campaign_id, person_id, rpc, fake_openai)
    assert _status(rpc, campaign_id) == "running"
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            **_step(campaign_id, person_id, "follow"),
            "subject": "Hello again",
            "body": "Following up",
        },
    )
    sent = request_send(rpc, fake_openai, _step(campaign_id, person_id, "follow"))
    assert sent.get("status") == "completed", sent
    assert _status(rpc, campaign_id) == "completed"
    shown: list[str] = []
    for task in rpc.call("task.list", {})["tasks"]:
        campaigns: list[dict[str, Any]] = task.get("campaigns") or []
        shown += [str(c["status"]) for c in campaigns if c["id"] == campaign_id]
    assert shown and set(shown) == {"completed"}
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert "error" not in checked.result, checked.result
    assert _status(rpc, campaign_id) == "completed"
    assert len(fake_google.sent("rep@acme.com")) == 2


def test_a_campaign_whose_people_all_replied_is_finished_and_more_steps_reopen_it(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    thread_id = _intro_sent_and_seen(campaign_id, person_id, rpc, fake_openai)
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread_id,
            sender="Priya Shah <priya@acme.com>",
            to="Rep <rep@acme.com>",
            subject="Re: Hello",
            text="Interested, let's talk.",
            received=2_000_000_000_000,
        )
    )
    run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert _status(rpc, campaign_id) == "completed"
    campaign = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    revised = requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "action": "revise",
            "campaign_id": campaign_id,
            "expected_revision": campaign["revision"],
            "changes": {"desired_count": 2},
        },
    )
    assert revised["campaign"]["status"] == "running", revised


def test_an_instantly_campaign_is_finished_when_instantly_says_so(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert _status(rpc, campaign_id) == "running"
    fake_instantly.set_status(external_id, 3)
    requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert _status(rpc, campaign_id) == "completed"
