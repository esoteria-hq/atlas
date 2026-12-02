"""Launching a campaign on the rep's yes: `LaunchInstantlyCampaign` proposes an `instantly.send`
card for a campaign Atlas made (its emails, how many people, the sending accounts and the schedule)
and starts nothing; Approve activates it in Instantly without the model and reads it back; Dismiss
sends nothing. Adding people to a campaign that is sending, and activating through the general
call, are cards too; pausing prepares an Apply card."""

import json
from contextlib import closing
from typing import Any

import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from atlas.store.left_out import leave_out
from tests.api.action_decisions import commit, woken_told
from tests.api.instantly_chat import ACME_KEY, atlas_campaign, connect_instantly
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_results import result_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

UNKNOWN = (
    "Atlas can't tell whether Instantly started sending: check the campaign in Instantly before"
    " asking again."
)


@pytest.fixture(autouse=True)
def acme(fake_instantly: FakeInstantly, rpc: Rpc) -> FakeInstantly:
    """Priya's Instantly workspace, Acme Outbound, connected."""
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    connect_instantly(rpc, fake_instantly)
    return fake_instantly


def propose(
    fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json
) -> tuple[str, list[Json]]:
    """A chat run in which the model calls `tool` once; the session and the run's events."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="call-1"))
    fake_openai.reply("It's waiting for your approval.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Launch it")


def tool_output(fake_openai: FakeOpenAI) -> Json:
    item = result_item(fake_openai, "call-1")
    return json.loads(item["output"])


def activations(acme: FakeInstantly) -> list[str]:
    return [r.path for r in acme.requests if r.path.endswith("/activate")]


def test_launching_proposes_a_card_with_the_emails_people_accounts_and_schedule_and_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)

    session_id, events = propose(
        fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign}
    )

    card = card_of(events)
    assert card["kind"] == "instantly.send"
    assert card["session_id"] == session_id
    assert card["account"] == "Acme Outbound"
    assert card["summary"] == "Launch “Atlas: Germany” in Acme Outbound"
    assert card["status"] == "pending"
    assert card["campaign"] == {
        "action": "launch",
        "workspace": "Acme Outbound",
        "campaign": "Atlas: Germany",
        "atlas_mailboxes": False,
        "status": "draft",
        "people": 1,
        "adding": [],
        "left_out": [],
        "emails": [
            {"variants": [{"subject": "Hello", "text": "Hi {{firstName}}"}], "then_wait_days": 0.0}
        ],
        "cc": [],
        "bcc": [],
        "sending_accounts": ["priya@acme-mail.com"],
        "schedule": ["Mon,Tue,Wed,Thu,Fri 09:00-17:00 America/Danmarkshavn"],
        "daily_limit": 30,
        "stop_on_reply": True,
        "outcome": None,
    }
    assert tool_output(fake_openai)["approval_id"] == card["id"]
    assert tool_output(fake_openai)["message"] == (
        "Proposed: launching “Atlas: Germany” in Acme Outbound (1 person, 1 email in its"
        " sequence) is waiting for the user's approval in Atlas. Nothing has been sent."
    )
    assert activations(acme) == []
    assert acme.campaign(campaign)["status"] == 0


def test_approve_activates_the_campaign_without_the_model_and_says_it_is_sending(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    acme.requests.clear()
    requests_before = len(fake_openai.requests)

    answered = decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert answered["status"] == "sending"
    assert [update["status"] for update in updates] == ["sending", "sent"]
    assert [(r.method, r.path) for r in acme.requests] == [
        ("GET", f"/api/v2/campaigns/{campaign}"),
        ("GET", "/api/v2/campaigns/analytics"),
        ("POST", "/api/v2/leads/list"),
        ("POST", f"/api/v2/campaigns/{campaign}/activate"),
        ("GET", f"/api/v2/campaigns/{campaign}"),
    ]
    assert acme.campaign(campaign)["status"] == 1
    assert updates[-1]["campaign"]["outcome"] == "Sending: “Atlas: Germany” is active."
    assert updates[-1]["problem"] is None
    # Instantly takes the launch on: the user sees it launched, as the model hears it accepted.
    assert updates[-1]["outcome"]["word"] == "Launched"
    assert fake_openai.asked_nothing_new_since(requests_before)


def test_dismiss_sends_no_activate_request_and_the_campaign_stays_as_it_was(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})

    dismissed = decide(rpc, card_of(events), "dismiss")
    updates = updates_until_settled(rpc)

    assert dismissed["status"] == "dismissed"
    assert [update["status"] for update in updates] == ["dismissed"]
    assert activations(acme) == []
    assert acme.campaign(campaign)["status"] == 0


def test_the_card_cant_be_edited(fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})

    with pytest.raises(RpcError) as refused:
        decide(rpc, card_of(events), "approve", {"text": "Launch it tomorrow"})

    assert refused.value.code == -32602
    assert activations(acme) == []


def test_a_campaign_atlas_didnt_make_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    theirs = acme.add_campaign("ws-acme", "Raj's DACH push", status=2)
    acme.add_lead("ws-acme", "jonas@werk2.de", campaign_id=theirs)

    _, events = propose(
        fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": "Raj's DACH push"}
    )

    [step] = [e["payload"] for e in events if e["type"] == "tool.complete"]
    assert step["ok"] is False
    assert tool_output(fake_openai)["error"] == (
        "“Raj's DACH push” isn't a campaign Atlas made in Acme Outbound, and Atlas never launches"
        " a campaign it didn't make. The user can launch it in Instantly."
    )
    assert not [e for e in events if e["type"] == "approval.request"]
    assert rpc.call("approval.list")["cards"] == []
    assert activations(acme) == []


@pytest.mark.parametrize(
    ("status", "words"),
    [
        (1, "“Atlas: Germany” is already sending in Acme Outbound: there's nothing to launch."),
        (
            3,
            "“Atlas: Germany” is completed in Acme Outbound, so Atlas won't launch it. The user"
            " can look at it in Instantly.",
        ),
    ],
)
def test_a_campaign_sending_or_done_is_answered_in_words_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, status: int, words: str
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, status)

    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": "Atlas: Germany"})

    assert tool_output(fake_openai)["message"] == words
    assert not [e for e in events if e["type"] == "approval.request"]
    assert activations(acme) == []


def test_a_campaign_with_nobody_in_it_is_answered_in_words_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.answer(
        "GET",
        "/api/v2/campaigns/analytics",
        [{"campaign_id": campaign, "leads_count": 0}],
    )

    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})

    assert tool_output(fake_openai)["message"] == (
        "“Atlas: Germany” has nobody in it yet, so launching it would send nothing. Add people"
        " first."
    )
    assert not [e for e in events if e["type"] == "approval.request"]


@pytest.mark.parametrize(
    ("after_activating", "said"),
    [
        (
            "keeps it a draft",
            "Instantly took the launch, but says “Atlas: Germany” is draft.",
        ),
        (
            "won't be read",
            "Instantly took the launch, but Atlas couldn't read the campaign back: check it in"
            " Instantly.",
        ),
    ],
)
def test_the_outcome_is_what_instantly_says_of_the_campaign_after_the_launch(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, after_activating: str, said: str
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    activating = Hold()
    if after_activating == "keeps it a draft":
        acme.answer("POST", f"/api/v2/campaigns/{campaign}/activate", {"id": campaign})
    else:
        # The campaign reads well at Approve, and fails only once the launch went.
        acme.hold("POST", f"/api/v2/campaigns/{campaign}/activate", activating)

    decide(rpc, card_of(events), "approve")
    if after_activating == "won't be read":
        activating.wait_reached()
        acme.fail("GET", f"/api/v2/campaigns/{campaign}", 500, "Internal error")
        activating.release()
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "sent"
    assert updates[-1]["campaign"]["outcome"] == said


def test_instantly_refusing_the_launch_fails_the_card_in_its_words(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    acme.fail("POST", f"/api/v2/campaigns/{campaign}/activate", 400, "No sending accounts.")

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        "Instantly answered with an error (400): No sending accounts. Nothing was sent."
    )
    assert updates[-1]["campaign"]["outcome"] is None


def test_a_launch_cut_off_ends_unknown_with_where_to_check_and_is_never_tried_again(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    acme.cut_off("POST", f"/api/v2/campaigns/{campaign}/activate")

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "unknown"
    assert updates[-1]["problem"] == UNKNOWN
    assert len(activations(acme)) == 1


def test_a_launch_cut_off_by_a_restart_is_unknown_and_never_run_again(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly, clock: MovableClock
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    session_id, events = propose(
        fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign}
    )
    hold = Hold()
    acme.hold("POST", f"/api/v2/campaigns/{campaign}/activate", hold)
    decide(rpc, card_of(events), "approve")
    hold.wait_reached()

    restarted = create_app(
        openai=fake_openai.client(), clock=clock, providers=Providers(acme.provider())
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        history = Rpc(socket).call("session.history", {"session_id": session_id})
    hold.release()
    updates_until_settled(rpc)

    reply = history["messages"][-1]
    card = next(part["card"] for part in reply["parts"] if part["kind"] == "approval")
    assert (card["kind"], card["status"], card["problem"]) == ("instantly.send", "unknown", UNKNOWN)
    assert len(activations(acme)) == 1


def test_the_outcome_reaches_the_session_that_proposed_it_with_its_next_message(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    # A chat's held action: its Allow wakes Atlas with what the launch did (`api/chat_wakes.py`).
    fake_openai.reply("It's live.")
    commit(fake_openai, rpc, events)

    told = woken_told(fake_openai.requests)
    assert "Launch “Atlas: Germany” in Acme Outbound" in told
    assert "accepted it; Sending: “Atlas: Germany” is active." in told


def add_leads(
    fake_openai: FakeOpenAI, rpc: Rpc, campaign: str, leads: list[Json]
) -> tuple[str, list[Json]]:
    """A chat run in which the model adds `leads` to the campaign through RunInstantlyMethod."""
    arguments = {"method": "bulkAddLeads", "body": {"campaign_id": campaign, "leads": leads}}
    return propose(fake_openai, rpc, "RunInstantlyMethod", arguments)


def test_adding_people_to_a_campaign_that_is_sending_proposes_a_card_and_adds_nobody(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, 1)
    with closing(connect()) as database:
        leave_out(database, email="raj@werk9.de", now=2.0)

    _, events = add_leads(
        fake_openai,
        rpc,
        campaign,
        [{"email": "lena@werk2.de", "first_name": "Lena"}, {"email": "raj@werk9.de"}],
    )

    card = card_of(events)
    assert card["kind"] == "instantly.send"
    assert card["summary"] == "Add 1 person to “Atlas: Germany”, which is sending"
    assert card["campaign"] | {"emails": []} == {
        "action": "add_people",
        "workspace": "Acme Outbound",
        "campaign": "Atlas: Germany",
        "atlas_mailboxes": False,
        "status": "active",
        "people": 1,
        "adding": ["lena@werk2.de"],
        "left_out": ["raj@werk9.de"],
        "emails": [],
        "cc": [],
        "bcc": [],
        "sending_accounts": ["priya@acme-mail.com"],
        "schedule": ["Mon,Tue,Wed,Thu,Fri 09:00-17:00 America/Danmarkshavn"],
        "daily_limit": 30,
        "stop_on_reply": True,
        "outcome": None,
    }
    assert tool_output(fake_openai)["message"] == (
        "Proposed: adding 1 person to “Atlas: Germany”, which is active in Acme Outbound, is"
        " waiting for the user's approval in Atlas: they'd get its emails at once. Nothing has"
        " been sent. Left out 1 lead the user left out: raj@werk9.de."
    )
    assert not [r for r in acme.requests if r.path == "/api/v2/leads/add"]
    assert acme.leads_in(campaign) == ["anna@werk1.de"]


def test_approve_adds_them_skipping_the_workspace_and_anyone_left_out_since(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, 1)
    acme.add_lead("ws-acme", "jonas@werk2.de")
    leads = [{"email": "lena@werk2.de"}, {"email": "jonas@werk2.de"}, {"email": "ida@werk3.de"}]
    _, events = add_leads(fake_openai, rpc, campaign, leads)
    with closing(connect()) as database:
        leave_out(database, email="ida@werk3.de", now=2.0)
    acme.requests.clear()

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    [added] = [r for r in acme.requests if r.method != "GET"]
    assert (added.method, added.path) == ("POST", "/api/v2/leads/add")
    assert added.body == {
        "campaign_id": campaign,
        "leads": [{"email": "lena@werk2.de"}, {"email": "jonas@werk2.de"}],
        "skip_if_in_workspace": True,
    }
    assert acme.leads_in(campaign) == ["anna@werk1.de", "lena@werk2.de"]
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["campaign"]["outcome"] == (
        "Added 1 person to “Atlas: Germany”. Not added: 1 already in a campaign"
        " or list in the workspace; 1 you left out since."
    )


def test_adding_people_to_a_paused_campaign_waits_for_apply(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)

    _, events = add_leads(fake_openai, rpc, campaign, [{"email": "lena@werk2.de"}])

    assert acme.leads_in(campaign) == ["anna@werk1.de"]
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert acme.leads_in(campaign) == ["anna@werk1.de", "lena@werk2.de"]


def test_activating_through_the_general_call_proposes_the_launch_card(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)

    _, events = propose(
        fake_openai,
        rpc,
        "RunInstantlyMethod",
        {"method": "activateCampaign", "parameters": {"id": campaign}},
    )

    card = card_of(events)
    assert (card["kind"], card["campaign"]["action"]) == ("instantly.send", "launch")
    assert card["summary"] == "Launch “Atlas: Germany” in Acme Outbound"
    assert tool_output(fake_openai)["approval_id"] == card["id"]
    assert activations(acme) == []


def test_pausing_a_launched_campaign_waits_for_apply(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    _, events = propose(fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign})
    # The launch's own receipt turn is answered and finished, or it could take the pause's reply.
    commit(fake_openai, rpc, events)
    acme.requests.clear()

    _, events = propose(
        fake_openai,
        rpc,
        "RunInstantlyMethod",
        {"method": "pauseCampaign", "parameters": {"id": campaign}},
    )

    assert acme.requests == []
    assert commit(fake_openai, rpc, events)["status"] == "sent"
    assert [(r.method, r.path) for r in acme.requests] == [
        ("POST", f"/api/v2/campaigns/{campaign}/pause")
    ]
    assert acme.campaign(campaign)["status"] == 2


def test_an_accepted_pause_with_a_lost_reply_waits_for_reconciliation(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, 1)
    _, events = propose(
        fake_openai,
        rpc,
        "RunInstantlyMethod",
        {
            "method": "pauseCampaign",
            "parameters": {"id": campaign},
        },
    )
    acme.cut_off("POST", f"/api/v2/campaigns/{campaign}/pause")
    assert commit(fake_openai, rpc, events)["status"] == "unknown"
    assert acme.campaign(campaign)["status"] == 2
    assert len([r for r in acme.requests if r.method == "POST"]) == 1
    waiting = next(
        task for task in rpc.call("task.list")["tasks"] if task["wait_reason"] == "reconciliation"
    )
    assert rpc.call("task.continue", {"task_id": waiting["id"]}) == {"accepted": False}


def test_adding_people_the_rep_has_all_left_out_since_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    campaign = atlas_campaign(fake_openai, rpc, acme)
    acme.set_status(campaign, 1)
    _, events = add_leads(fake_openai, rpc, campaign, [{"email": "lena@werk2.de"}])
    with closing(connect()) as database:
        leave_out(database, email="lena@werk2.de", now=2.0)
    acme.requests.clear()

    decide(rpc, card_of(events), "approve")
    updates = updates_until_settled(rpc)

    assert updates[-1]["status"] == "failed"
    assert updates[-1]["problem"] == (
        "Everyone it would add was left out since, so nothing was sent."
    )
    assert acme.requests == []


def test_a_chat_task_leaves_the_launch_card_waiting_and_sends_only_on_approve(
    fake_openai: FakeOpenAI, rpc: Rpc, acme: FakeInstantly
) -> None:
    """Requested external actions wait for their exact review click, including campaign Launch
    (docs/adr/2026-10-12-external-actions-wait-for-exact-review.md)."""
    campaign = atlas_campaign(fake_openai, rpc, acme)

    session_id, events = propose(
        fake_openai, rpc, "LaunchInstantlyCampaign", {"campaign": campaign}
    )

    with closing(connect()) as database:
        [(tasks,)] = database.execute(
            "SELECT count(*) FROM tasks WHERE session_id = ?", (session_id,)
        ).fetchall()
        [(requested,)] = database.execute("SELECT count(*) FROM requested_actions").fetchall()
    assert tasks == 1
    assert requested == 0
    card = card_of(events)
    assert card["status"] == "pending"
    assert [waiting["id"] for waiting in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert "action_id" not in tool_output(fake_openai)
    assert activations(acme) == []

    decide(rpc, card, "approve")

    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert activations(acme) == [f"/api/v2/campaigns/{campaign}/activate"]
