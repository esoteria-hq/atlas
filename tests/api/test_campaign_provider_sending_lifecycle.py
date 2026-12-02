"""An owned provider sequence's lifecycle fences: a personalized launch is owned and reused, a pause
and resume keep one campaign and a task's Stop pauses it, a recipient left out after launch pauses
the owned queue, a failed Stop's pause is tried again until the provider confirms it, a check pauses
again a stopped campaign the provider still sends, and deleting the task that owns a campaign stops
it."""

from contextlib import closing

from atlas.store.db import connect
from atlas.store.rolodex_people import leave_out
from tests.api.campaign_sending_cases import CAMPAIGNS, requested
from tests.api.rpc import Rpc
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI


def test_personalized_provider_launch_is_owned_and_reused(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    launch_summaries = [
        step["summary"]
        for task in rpc.call("task.list")["tasks"]
        for step in task["steps"]
        if step["name"] == "LaunchCampaign"
    ]
    assert "This campaign step is ready for your approval." in launch_summaries
    assert not any("Retained campaign receipt" in summary for summary in launch_summaries)
    added = next(r for r in fake_instantly.requests if r.path.endswith("/leads/add"))
    assert added.body["leads"][0]["custom_variables"]["atlasSubject_0"] == "A question for Acme"
    assert added.body["leads"][0]["custom_variables"]["atlasBody_0"].startswith("Hi Priya,")
    # A Stacked campaign's body is its drafts alone: no footer.
    made = next(r for r in fake_instantly.requests if (r.method, r.path) == ("POST", CAMPAIGNS))
    assert made.body["sequences"][0]["steps"][0]["variants"][0]["body"] == "{{atlasBody_0}}"
    again = requested(
        fake_openai,
        rpc,
        "LaunchCampaign",
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
        },
    )
    assert again["reused"] is True
    assert again["provider_campaign_id"] == external_id
    assert len([r for r in fake_instantly.requests if r.path.endswith("/activate")]) == 1


def test_provider_pause_resume_keeps_one_campaign_and_task_stop_pauses_it(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    paused = requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "action": "pause",
        },
    )
    assert paused["campaign"]["status"] == "paused"
    assert paused["provider_control"]["status"] == "completed", paused
    resumed = requested(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {
            "campaign_id": campaign_id,
            "expected_revision": 2,
            "action": "resume",
        },
    )
    assert resumed["campaign"]["revision"] == 3
    launched = requested(
        fake_openai,
        rpc,
        "LaunchCampaign",
        {
            "campaign_id": campaign_id,
            "expected_revision": 3,
        },
    )
    assert launched["status"] == "completed", launched
    assert (
        len(
            [
                r
                for r in fake_instantly.requests
                if r.path.endswith("/campaigns") and r.method == "POST"
            ]
        )
        == 1
    )
    rpc.call("task.stop", {"task_id": launched["task_id"]})
    saved = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    assert saved["status"] == "stopped"
    assert fake_instantly.campaign(external_id)["status"] == 2


def test_a_recipient_left_out_after_launch_pauses_the_owned_queue(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    leave_out("priya@acme.com", by="them", why="asked to stop", source="raw/2026/10/r.md")
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked["campaign"]["status"] == "paused"
    assert fake_instantly.campaign(external_id)["status"] == 2
    assert any("exclusion" in gap for gap in checked["gaps"]), checked["gaps"]


def test_a_failed_stop_pause_is_retried_until_the_provider_confirms_it(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    pause = f"/api/v2/campaigns/{external_id}/pause"
    fake_instantly.fail("POST", pause, 400, "Temporarily refused")
    stop = {"campaign_id": campaign_id, "expected_revision": 1, "action": "stop"}
    stopped = requested(fake_openai, rpc, "UpdateCampaign", stop)
    assert stopped["campaign"]["status"] == "stopped"
    assert stopped["provider_control"]["status"] == "failed", stopped
    saved = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    assert any("Provider pause is failed" in blocker for blocker in saved["blockers"])
    fake_instantly.recover("POST", pause)
    again = requested(fake_openai, rpc, "UpdateCampaign", {**stop, "expected_revision": 2})
    assert again["provider_control"]["status"] == "completed", again
    assert fake_instantly.campaign(external_id)["status"] == 2
    saved = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    assert not any("Provider pause" in blocker for blocker in saved["blockers"])


def test_a_check_repauses_a_stopped_campaign_the_provider_still_sends(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    pause = f"/api/v2/campaigns/{external_id}/pause"
    fake_instantly.fail("POST", pause, 400, "Temporarily refused")
    stop = {"campaign_id": campaign_id, "expected_revision": 1, "action": "stop"}
    requested(fake_openai, rpc, "UpdateCampaign", stop)
    fake_instantly.recover("POST", pause)
    fake_instantly.set_status(external_id, 1)
    requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert fake_instantly.campaign(external_id)["status"] == 2


def test_deleting_a_task_that_owns_a_campaign_stops_it_and_pauses_the_provider(
    owned_campaign: tuple[str, str],
    rpc: Rpc,
    fake_instantly: FakeInstantly,
) -> None:
    campaign_id, external_id = owned_campaign
    fake_instantly.set_status(external_id, 1)
    with closing(connect()) as database:
        (task_id,) = database.execute(
            "SELECT task_id FROM campaign_tasks WHERE campaign_id=? ORDER BY rowid DESC LIMIT 1",
            (campaign_id,),
        ).fetchone()
    assert rpc.call("task.delete", {"task_id": task_id})["accepted"]
    saved = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    assert saved["status"] == "stopped"
    assert fake_instantly.campaign(external_id)["status"] == 2
