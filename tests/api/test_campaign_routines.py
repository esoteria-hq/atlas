"""Campaign checks reuse goal-bounded automatic routines and quiet structured progress."""

from datetime import timedelta

from tests.api.campaign_sending_cases import requested
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import settled
from tests.api.test_campaign_checks import campaign_mailbox as campaign_mailbox
from tests.api.test_campaign_checks import request_send
from tests.api.test_campaign_crm_sync import configure
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail


def test_campaign_goal_schedules_a_scoped_check_and_unchanged_occurrence_stays_quiet(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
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
    run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    args = {
        "name": "Founder reply check",
        "prompt": (
            f"Check campaign {campaign_id} using CheckCampaignMailbox. "
            "Read retained progress and stay quiet if unchanged. Do not send or spend.\n"
            "Finished when: Campaign reply review complete"
        ),
        "goal": f"campaign:{campaign_id}",
        "at": (clock() + timedelta(hours=1)).replace(tzinfo=None).isoformat(timespec="minutes"),
        "ends_at": (clock() + timedelta(days=1)).timestamp(),
    }
    creates(fake_openai, args)
    fake_openai.reply("Saved the bounded reply check.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        f"Check replies for campaign {campaign_id} when useful until tomorrow, "
        "without sending or spending.",
    )
    [routine] = [
        r for r in rpc.call("routine.list")["routines"] if r["name"] == "Founder reply check"
    ]
    assert routine["ends_at"] == args["ends_at"]
    fake_openai.reply(ToolCall("CheckCampaignMailbox", {"campaign_id": campaign_id}))
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("No new outcome.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert settled(rpc, task_id)["status"] == "completed"
    assert rpc.call("execution.list")["cards"] == []
    stopped = run_tool(
        fake_openai,
        rpc,
        "UpdateCampaign",
        {"campaign_id": campaign_id, "expected_revision": 1, "action": "stop"},
    )
    assert stopped.result["campaign"]["status"] == "stopped"
    goal = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine["id"])
    assert goal["automation"]["state"] == "stopped"
    assert goal["next_at"] is None


def test_a_routine_campaign_check_records_an_observed_reply_in_the_selected_crm(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_hubspot: FakeHubSpot,
    clock: MovableClock,
) -> None:
    campaign_id, person_id = campaign_mailbox
    configure(rpc, fake_openai, fake_google, fake_hubspot, clock, campaign_id)
    send = {
        "campaign_id": campaign_id,
        "expected_revision": 2,
        "person_id": person_id,
        "sequence_step_id": "intro",
    }
    assert requested(fake_openai, rpc, "SendCampaignMessage", send)["status"] == "completed"
    checked = requested(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    thread = next(e["thread_id"] for e in checked["events"] if e["kind"] == "sent")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread,
            sender="Priya Patel <priya@acme.com>",
            to="rep@acme.com",
            subject="Re: Hello",
            text="Happy to talk next week.",
            received=2_000_000_000_000,
        )
    )
    creates(
        fake_openai,
        {
            "name": "Campaign reply check",
            "prompt": f"Check campaign {campaign_id} using CheckCampaignMailbox.\n"
            "Finished when: Campaign reply review complete",
            "goal": f"campaign:{campaign_id}",
            "at": (clock() + timedelta(hours=1)).replace(tzinfo=None).isoformat(timespec="minutes"),
            "ends_at": (clock() + timedelta(days=1)).timestamp(),
        },
    )
    fake_openai.reply("Saved the reply check.")
    rpc.submit(
        rpc.call("session.create")["session_id"],
        f"Check replies for campaign {campaign_id} until tomorrow and keep the CRM current.",
    )
    [routine] = [
        r for r in rpc.call("routine.list")["routines"] if r["name"] == "Campaign reply check"
    ]
    notes_before = len([r for r in fake_hubspot.writes if r.url.path.endswith("/notes")])
    fake_openai.reply(
        ToolCall("CheckCampaignMailbox", {"campaign_id": campaign_id}, call_id="check")
    )
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": False}))
    fake_openai.reply("Priya replied; the CRM has the note.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert settled(rpc, task_id)["status"] == "completed"
    result = tool_output(fake_openai, "check")
    assert result["crm_sync"]["incomplete"] is False, result["crm_sync"]
    notes = [r for r in fake_hubspot.writes if r.url.path.endswith("/notes")]
    assert len(notes) == notes_before + 1
    assert "Happy to talk next week." in notes[-1].body["properties"]["hs_note_body"]
    assert len(fake_google.sent("rep@acme.com")) == 1
