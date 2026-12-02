"""Requested external actions wait for the rep's exact card decision."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from atlas.store import routines
from atlas.store.db import connect
from tests.api.cloud_computers import name_cloud_computer
from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.model_calls import deciding
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.api.tool_runs import steps
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.waits import HANG_GUARD

# Made files are looked at before they may go to the drive.
pytestmark = pytest.mark.usefixtures("pages_look_fine")

type Json = dict[str, Any]


def test_requested_private_calendar_time_runs_without_apply(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall(
            "EditCalendarEvent",
            {
                "action": "create",
                "title": "Focus",
                "start": "2026-10-13T09:00:00Z",
                "end": "2026-10-13T10:00:00Z",
            },
        )
    )
    fake_openai.reply("Focus time is on your calendar.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Put focus time on my calendar tomorrow at 9")
    assert not any(event["type"] == "approval.request" for event in events)
    assert rpc.call("approval.list")["cards"] == []
    [change] = fake_google.calendar("vivek@esoteria.ai").changes
    assert change.send_updates == "none"


def test_email_request_prepares_a_card_without_sending(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall(
            "email_send", {"to": ["priya@acme.com"], "subject": "Thursday", "body": "3 works."}
        )
    )
    fake_openai.reply("Ready for your Send.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Send Priya an email confirming Thursday at 3")
    assert fake_google.sent("vivek@esoteria.ai") == []
    card = card_of(events)
    assert card["status"] == "pending"
    assert card["email"]["body"] == "3 works."
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_google.sent("vivek@esoteria.ai")) == 1


def test_a_chat_turn_that_leaves_a_card_ends_and_its_yes_runs_without_the_model(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall("email_send", {"to": ["priya@acme.com"], "subject": "Hello", "body": "Hi Priya"})
    )
    fake_openai.reply("Ready for your Send.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send Priya this hello email"))
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("completed", None)
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert (notice["kind"], notice["session_id"]) == ("approval", session)
    asked = len(fake_openai.requests)

    # The wake asks for its reply through SendToUser (`card_wakes`).
    fake_openai.reply(ToolCall("SendToUser", {"content": "Sent.", "end_turn": True}))
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    rpc.settle_review_turns()

    # The send ran in the engine; only then did Send wake Atlas once to reply (`chat_wakes`).
    [woken] = fake_openai.requests[asked:]
    assert "The user pressed Send on your email draft card" in json.dumps(woken["input"])
    [drafted] = rpc.call("task.list", {"task_id": task["id"]})["tasks"]
    assert drafted["status"] == "completed"
    # The wake told it; the user's next message doesn't tell it again.
    fake_openai.reply("It went.")
    rpc.submit(session, "Did it go?")
    told = str(fake_openai.requests[-1]["input"])
    assert f"[Cards decided since the user's last message: card {card['id']}" not in told
    assert len(fake_google.sent("vivek@esoteria.ai")) == 1


def test_a_chat_cards_failed_send_asks_the_user_whether_it_went(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall("email_send", {"to": ["priya@acme.com"], "subject": "Hi", "body": "Hi"})
    )
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send Priya a hello email"))
    fake_google.lose_send_response = True
    # Nor can Gmail say afterwards whether it went (`tests/api/test_stamped_sends.py`).
    fake_google.fail_gmail_after("vivek@esoteria.ai", 0, 503)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "unknown"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "reconciliation")


def test_new_chat_directions_withdraw_the_old_card_and_prepare_the_revision(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    args = {"to": ["priya@acme.com"], "subject": "Hello", "body": "Original"}
    fake_openai.reply(ToolCall("email_send", args))
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    old = card_of(rpc.submit(session, "Send Priya this email"))
    fake_openai.reply(ToolCall("email_send", {**args, "body": "Thursday at 4"}))
    fake_openai.reply("Revised card ready.")
    revised = card_of(rpc.submit(session, "Change the body to Thursday at 4"))
    assert revised["email"]["body"] == "Thursday at 4"
    with pytest.raises(RpcError):
        decide(rpc, old, "approve")
    assert fake_google.sent("vivek@esoteria.ai") == []
    decide(rpc, revised, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert fake_google.sent("vivek@esoteria.ai")[0].body() == "Thursday at 4\n"


def test_uncertain_send_requires_receipt_reconciliation_without_retry(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall("email_send", {"to": ["priya@acme.com"], "subject": "Hi", "body": "Hi"})
    )
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send Priya a hello email"))
    fake_google.lose_send_response = True
    # Nor can Gmail say afterwards whether it went (`tests/api/test_stamped_sends.py`).
    fake_google.fail_gmail_after("vivek@esoteria.ai", 0, 503)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "unknown"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "reconciliation")
    assert rpc.call("task.continue", {"task_id": task["id"]}) == {"accepted": False}
    assert rpc.call(
        "task.resolve",
        {
            "task_id": task["id"],
            "call_id": task["steps"][0]["call_id"],
            "outcome": "completed",
            "receipt": "Confirmed in Sent mail",
        },
    ) == {"accepted": True}
    resolved = updates_until_settled(rpc)[-1]
    assert resolved["status"] == "sent"
    assert len(fake_google.sent("vivek@esoteria.ai")) == 1


def test_card_edits_are_the_only_payload_sent_and_duplicate_click_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "to": ["priya@acme.com"],
                "subject": "Hello",
                "body": "Original",
            },
        )
    )
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send Priya an email"))
    decide(rpc, card, "approve", {"body": "The rep's reviewed words"})
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = fake_google.sent("vivek@esoteria.ai")
    assert sent.body() == "The rep's reviewed words\n"
    with pytest.raises(RpcError):
        decide(rpc, card, "approve")
    assert len(fake_google.sent("vivek@esoteria.ai")) == 1


def test_dismissal_sends_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "to": ["priya@acme.com"],
                "subject": "Hello",
                "body": "Original",
            },
        )
    )
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send Priya an email"))
    assert decide(rpc, card, "dismiss")["status"] == "dismissed"
    with pytest.raises(RpcError):
        decide(rpc, card, "approve")
    assert fake_google.sent("vivek@esoteria.ai") == []


def test_pending_card_survives_engine_restart_without_sending(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    args = {"to": ["priya@acme.com"], "subject": "Hello", "body": "Hi Priya"}
    fake_openai.reply(ToolCall("email_send", args))
    fake_openai.reply("Ready for Send.")
    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        first = Rpc(socket)
        connect_google(first, client, fake_google, "vivek@esoteria.ai")
        session = first.call("session.create")["session_id"]
        card = card_of(first.submit(session, "Send Priya a hello email"))
    assert fake_google.sent("vivek@esoteria.ai") == []
    app = create_app(
        openai=fake_openai.client(), providers=Providers(fake_google.provider()), clock=clock
    )
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        restarted = Rpc(socket)
        [task] = restarted.call("task.list", {"session_id": session})["tasks"]
        assert (task["status"], task["wait_reason"]) == ("completed", None)
        assert restarted.call("approval.list")["cards"][0]["id"] == card["id"]
        assert fake_google.sent("vivek@esoteria.ai") == []
        decide(restarted, card, "approve")
        assert updates_until_settled(restarted)[-1]["status"] == "sent"
    assert len(fake_google.sent("vivek@esoteria.ai")) == 1


def told(fake_openai: FakeOpenAI, call_id: str) -> str:
    """What the model was given back for its call `call_id`."""
    return next(
        item["output"]
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == call_id and item["type"] == "function_call_output"
    )


def save_card_of_atlas_own_work(fake_openai: FakeOpenAI, rpc: Rpc, made: Json) -> Json:
    """The save card a file WriteDocument makes with `made` waits on, in work Atlas started
    itself, before the file goes into the user's drive; the work that made it finished."""
    routine_id = rpc.call(
        "routine.save",
        {
            "name": "Deal sheet",
            "instruction": "Make the deal sheet.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1"},
        },
    )["routine"]["id"]
    with closing(connect()) as database:
        routines.made_by_atlas(database, routine_id, "atlas_initiated", "a-wake-up")
        database.commit()
    # The routine's own instruction would say to save it to the drive.
    fake_openai.reply(ToolCall("WriteDocument", {**made, "save_to_drive": True}))
    fake_openai.reply("The file is made.")
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    # Making a spreadsheet's preview pages can take seconds on a busy machine.
    deadline = time.monotonic() + HANG_GUARD
    while (
        rpc.call("execution.get", {"task_id": task_id})["card"]["task"]["status"]
        in {"ready", "running"}
        or deciding()
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [card] = rpc.call("approval.list")["cards"]
    return card


def test_reviewed_upload_cannot_switch_provider_when_its_connection_is_removed(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    account = "vivek@esoteria.ai"
    google = connect_google(rpc, browser, fake_google, account)
    connect_microsoft(rpc, browser, fake_microsoft, account)
    card = save_card_of_atlas_own_work(
        fake_openai,
        rpc,
        {
            "name": "Deals.xlsx",
            "sheets": [{"name": "Deals", "rows": [["Account", "Amount"], ["Acme", 120]]}],
            "drive_account": account,
        },
    )
    rpc.call("connection.remove", {"connection_id": google})
    fake_openai.reply("Nothing went into a drive.")
    decide(rpc, card, "approve")
    done = updates_until_settled(rpc)[-1]
    assert done["status"] == "failed"
    assert fake_google.drive(account).files == []
    assert fake_microsoft.drive(account).files == []


def test_an_accepted_upload_with_a_lost_reply_waits_for_reconciliation_without_retry(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    account = "vivek@esoteria.ai"
    connect_google(rpc, browser, fake_google, account)
    fake_cloud_computer.file("work/deck.txt", b"Reviewed terms")
    fake_google.lose_upload_response = True
    fake_openai.reply(ToolCall("UploadFile", {"path": "work/deck.txt"}))
    fake_openai.reply("The upload needs its outcome checked.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Save this deck into my Drive")
    assert not any(event["type"] == "approval.request" for event in events)
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["wait_reason"] == "reconciliation"
    assert rpc.call("task.continue", {"task_id": task["id"]}) == {"accepted": False}
    assert len(fake_google.drive(account).files) == 1
    assert rpc.call("task.continue", {"task_id": task["id"]}) == {"accepted": False}
    assert len(fake_google.drive(account).files) == 1


def test_a_send_gmail_fails_on_its_side_is_never_posted_again(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    waits: list[float],
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall("email_send", {"to": ["priya@acme.com"], "subject": "Hi", "body": "Hi"})
    )
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send Priya a hello email"))
    fake_google.refuse_gmail("vivek@esoteria.ai", 503)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "unknown"
    sends = [r for r in fake_google.requests if r.url.path.endswith("/messages/send")]
    after = fake_google.requests[fake_google.requests.index(sends[0]) + 1 :]
    # Atlas only looks in Sent for its card's stamp after that (`checked_sends`): reads, which a
    # busy Gmail may be asked again, never a second send.
    assert len(sends) == 1
    assert {r.method for r in after} <= {"GET"}


def test_a_repeated_card_with_its_heading_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    args = {
        "to": ["priya@acme.com"],
        "subject": "Hello",
        "body": "Hi Priya",
        "heading": "Say hello to Priya",
    }
    fake_openai.reply(ToolCall("email_send", args, call_id="first-send"))
    fake_openai.reply(ToolCall("email_send", args, call_id="second-send"))
    fake_openai.reply("Ready for Send.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Send Priya a hello email")
    second = steps(session)[1]
    assert (second["ok"], second["summary"]) == (True, "Already prepared: it waits for your yes.")
    assert "already has a pending card" in told(fake_openai, "second-send")
    assert len(rpc.call("approval.list")["cards"]) == 1


def test_a_second_waiting_card_for_the_same_email_is_refused_in_any_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    to_priya = {"to": ["priya@acme.com"], "subject": "Thursday"}
    fake_openai.reply(ToolCall("email_send", {**to_priya, "body": "3 works."}))
    fake_openai.reply("Ready.")
    first = card_of(rpc.submit(rpc.call("session.create")["session_id"], "Tell Priya 3 works"))
    again_args = {**to_priya, "subject": "Re: thursday", "body": "3?"}
    fake_openai.reply(ToolCall("email_send", again_args, call_id="again"))
    fake_openai.reply(ToolCall("email_send", {**to_priya, "subject": "Pricing", "body": "Here."}))
    fake_openai.reply("Ready.")
    follow_up = rpc.call("session.create")["session_id"]
    rpc.submit(follow_up, "Follow up with Priya")
    again, other = steps(follow_up)
    assert (again["ok"], again["summary"]) == (True, "Already drafted: it waits for your Send.")
    assert first["id"] not in again["summary"]
    assert first["id"] in told(fake_openai, "again")
    assert other["ok"] is True
    assert len(rpc.call("approval.list")["cards"]) == 2


def test_in_a_chat_the_answer_to_did_this_go_through_comes_back_as_the_users_message(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    """`.scratch/chat-cards/issues/13-did-this-go-through-in-chat.md`: asked only after Atlas
    looked, the answer reaches Atlas as the user's message, naming the question, and it replies."""
    connect_google(rpc, browser, fake_google, "vivek@esoteria.ai")
    fake_openai.reply(
        ToolCall("email_send", {"to": ["priya@acme.com"], "subject": "Hi", "body": "Hi"})
    )
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Send Priya a hello email"))
    fake_google.lose_send_response = True
    fake_google.fail_gmail_after("vivek@esoteria.ai", 0, 503)
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "unknown"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    [step] = [s for s in task["steps"] if s["status"] == "uncertain"]
    asked = len(fake_openai.requests)
    fake_openai.reply("Thanks, I'll log it as sent.")

    accepted = rpc.call(
        "task.resolve",
        {
            "task_id": task["id"],
            "call_id": step["call_id"],
            "outcome": "completed",
            "receipt": "I see it in my Sent folder.",
        },
    )
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        "Answering your question" in json.dumps(r["input"]) for r in fake_openai.requests[asked:]
    ):
        assert time.monotonic() < deadline, "Atlas never heard the answer"
        time.sleep(0.05)

    assert accepted["accepted"]
    told = next(
        json.dumps(r["input"])
        for r in fake_openai.requests[asked:]
        if "Answering your question" in json.dumps(r["input"])
    )
    assert "Did this go through" in told and "Yes, it went through" in told
    assert "I see it in my Sent folder." in told
