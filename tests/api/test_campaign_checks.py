"""Campaign checks retain only connected provider observations and stop owned follow-ups; a Stacked
campaign's email goes as it was written, with no footer."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from atlas.store.prospects import Prospect, make_list
from tests.api.campaign_reviews import requested_campaign_action
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.sales_quotes import save_address
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail


@pytest.fixture
def campaign_mailbox(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> tuple[str, str]:
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    connection = next(
        c["id"] for c in rpc.call("connection.list")["connections"] if c["provider"] == "google"
    )
    with closing(connect()) as database:
        listed = make_list(
            database,
            name="Founders",
            ask="UK founders",
            source="hunter",
            search={},
            people=[Prospect(name="Priya Shah", email="priya@acme.com", email_status="verified")],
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
                "name": "Founder sequence",
                "mode": "send",
                "audience": "UK founders",
                "desired_count": 1,
                "requirements": ["draft", "sending"],
                "prospect_list_id": listed.list.id,
                "sender_connection_id": connection,
                "sender_accounts": ["rep@acme.com"],
                "schedule": "now",
                "sequence": [
                    {"id": "intro", "subject": "Hello", "body": "Introduce us"},
                    {"id": "follow", "subject": "Hello again", "body": "Follow up"},
                ],
            },
        },
    )
    campaign_id = made.result["campaign"]["id"]
    person_id = f"{listed.list.id}:1"
    run_tool(
        fake_openai,
        rpc,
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
    )
    return campaign_id, person_id


def request_send(rpc: Rpc, fake_openai: FakeOpenAI, arguments: dict[str, Any]) -> dict[str, Any]:
    return requested_campaign_action(
        fake_openai,
        rpc,
        "SendCampaignMessage",
        arguments,
        prompt="Send this saved introduction using my connected mailbox.",
        call_id="send",
    )


def test_a_campaign_paused_while_its_send_waits_on_its_card_sends_nothing_and_blocks_nothing(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    arguments = {
        "campaign_id": campaign_id,
        "expected_revision": 1,
        "person_id": person_id,
        "sequence_step_id": "intro",
    }
    fake_openai.reply(ToolCall("SendCampaignMessage", arguments, call_id="send"))
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Send this saved introduction using my connected mailbox.")
    with closing(connect()) as database:
        database.execute("UPDATE campaigns SET status='paused' WHERE id=?", (campaign_id,))
        database.commit()

    [card] = rpc.call("approval.list")["cards"]
    with pytest.raises(RpcError, match="paused"):
        decide(rpc, card, "approve")

    assert fake_google.sent("rep@acme.com") == []
    with closing(connect()) as database:
        uncertain = database.execute("SELECT 1 FROM task_steps WHERE status='uncertain'")
        assert uncertain.fetchone() is None


def test_a_stacked_campaign_email_goes_as_written_with_no_footer(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    save_address(rpc)

    sent = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )

    assert sent["status"] == "completed", sent
    [email] = fake_google.sent("rep@acme.com")
    assert email.body() == "Hi Priya, could a call help?\n"


def test_checks_deduplicate_connected_reply_evidence_and_stop_owned_followups(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    first = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert first.get("status") == "completed", first
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked.result.get("changed") is True, checked.result
    assert checked.result["campaign"]["progress"]["sent"] == 1
    assert checked.result["campaign"]["progress"]["delivered"] == 0
    thread_id = checked.result["events"][0]["thread_id"]
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread_id,
            sender="Priya Shah <priya@acme.com>",
            to="Rep <rep@acme.com>",
            subject="Re: Hello",
            text="Interested. Send me more details.",
            received=2_000_000_000_000,
        )
    )
    replied = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert replied.result["changed"] is True
    assert replied.result["campaign"]["progress"]["replied"] == 1
    again = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert again.result["changed"] is False
    assert again.result["campaign"]["progress"]["replied"] == 1
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "follow",
            "subject": "Hello again",
            "body": "Following up",
        },
    )
    stopped = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "follow",
        },
    )
    assert "replied" in stopped["error"].lower()
    assert len(fake_google.sent("rep@acme.com")) == 1


def test_followup_needs_confirmed_send_and_uses_the_owned_thread(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    first = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert first["status"] == "completed"
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "follow",
            "subject": "Hello again",
            "body": "Following up",
        },
    )
    unconfirmed = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "follow",
        },
    )
    assert "confirmed" in unconfirmed["error"].lower()
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    sent = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "follow",
        },
    )
    assert sent.get("status") == "completed", sent
    assert len(fake_google.sent("rep@acme.com")) == 2
    assert fake_google.sent("rep@acme.com")[1].thread_id == checked.result["events"][0]["thread_id"]


def test_deleting_the_origin_chat_preserves_effects_and_future_reconciliation(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    first = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    [task] = rpc.call("task.list", {"task_id": first["task_id"]})["tasks"]
    rpc.call("session.delete", {"session_id": task["session_id"]})
    retained = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]
    assert retained["progress"]["accepted"] == 1
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    assert checked.result["campaign"]["progress"]["sent"] == 1
    assert checked.result["gaps"] == []
    assert len(fake_google.sent("rep@acme.com")) == 1


def test_preparing_a_followup_does_not_overwrite_the_unsent_first_message(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "follow",
            "subject": "Hello again",
            "body": "Following up",
        },
    )
    sent = request_send(
        rpc,
        fake_openai,
        {
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "intro",
        },
    )
    assert sent.get("status") == "completed", sent
    assert fake_google.sent("rep@acme.com")[0].body() == "Hi Priya, could a call help?\n"


def test_failed_mailbox_receipt_replay_keeps_error_and_never_sends_again(
    campaign_mailbox: tuple[str, str],
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
) -> None:
    campaign_id, person_id = campaign_mailbox
    fake_google.refuse_gmail("rep@acme.com", 403)
    arguments = {
        "campaign_id": campaign_id,
        "expected_revision": 1,
        "person_id": person_id,
        "sequence_step_id": "intro",
    }
    first = request_send(rpc, fake_openai, arguments)
    assert first["status"] == "failed", first
    assert first["error"]
    fake_google.heal_gmail("rep@acme.com")
    again = request_send(rpc, fake_openai, arguments)
    assert again["reused"] is True
    assert again["status"] == "failed"
    assert again["error"] == first["error"]
    assert fake_google.sent("rep@acme.com") == []


def _sent_intro_and_prepared_follow_up(
    campaign_id: str, person_id: str, rpc: Rpc, fake_openai: FakeOpenAI
) -> str:
    """The intro sent and seen by a check, the follow-up drafted; the intro's thread."""
    first = request_send(rpc, fake_openai, _step(campaign_id, person_id, "intro"))
    assert first.get("status") == "completed", first
    checked = run_tool(fake_openai, rpc, "CheckCampaignMailbox", {"campaign_id": campaign_id})
    run_tool(
        fake_openai,
        rpc,
        "UpdateCampaignPerson",
        {
            "action": "draft",
            "campaign_id": campaign_id,
            "expected_revision": 1,
            "person_id": person_id,
            "sequence_step_id": "follow",
            "subject": "Hello again",
            "body": "Following up",
        },
    )
    return str(checked.result["events"][0]["thread_id"])


def _step(campaign_id: str, person_id: str, step: str) -> dict[str, Any]:
    return {
        "campaign_id": campaign_id,
        "expected_revision": 1,
        "person_id": person_id,
        "sequence_step_id": step,
    }


def _priya_replies(fake_google: FakeGoogle, thread_id: str) -> None:
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            thread_id=thread_id,
            sender="Priya Shah <priya@acme.com>",
            to="Rep <rep@acme.com>",
            subject="Re: Hello",
            text="Interested. Let's talk on Monday.",
            received=2_000_000_000_000,
        )
    )


def test_a_reply_no_check_has_seen_yet_still_stops_the_follow_up(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    thread_id = _sent_intro_and_prepared_follow_up(campaign_id, person_id, rpc, fake_openai)
    _priya_replies(fake_google, thread_id)
    stopped = request_send(rpc, fake_openai, _step(campaign_id, person_id, "follow"))
    assert "replied" in stopped["error"].lower(), stopped
    assert len(fake_google.sent("rep@acme.com")) == 1
    progress = rpc.call("campaign.get", {"campaign_id": campaign_id})["campaign"]["progress"]
    assert progress["replied"] == 1


def test_a_follow_up_whose_thread_cant_be_read_waits_and_goes_once_it_can(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    _sent_intro_and_prepared_follow_up(campaign_id, person_id, rpc, fake_openai)
    fake_google.refuse_gmail("rep@acme.com", 503)
    unread = request_send(rpc, fake_openai, _step(campaign_id, person_id, "follow"))
    assert "nothing was sent" in unread["error"].lower(), unread
    fake_google.heal_gmail("rep@acme.com")
    sent = request_send(rpc, fake_openai, _step(campaign_id, person_id, "follow"))
    assert sent.get("status") == "completed", sent
    assert len(fake_google.sent("rep@acme.com")) == 2


def test_a_follow_up_card_approved_after_the_person_replied_sends_nothing(
    campaign_mailbox: tuple[str, str], rpc: Rpc, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    campaign_id, person_id = campaign_mailbox
    thread_id = _sent_intro_and_prepared_follow_up(campaign_id, person_id, rpc, fake_openai)
    fake_openai.reply(ToolCall("SendCampaignMessage", _step(campaign_id, person_id, "follow")))
    rpc.submit(rpc.call("session.create")["session_id"], "Send the saved follow-up.")
    [card] = [c for c in rpc.call("approval.list")["cards"] if c["status"] == "pending"]
    _priya_replies(fake_google, thread_id)
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve", "edits": {}})
    done = updates_until_settled(rpc)[-1]
    assert done["status"] == "failed", done
    assert "replied" in done["problem"].lower()
    assert len(fake_google.sent("rep@acme.com")) == 1
