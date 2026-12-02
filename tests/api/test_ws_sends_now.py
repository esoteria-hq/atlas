"""Sends pick the draft card or send now (.scratch/approvals-auto-review/issues/05, harness v2
ticket 08), over /ws with a scripted reviewer: an email, Slack message or text waits on its draft
card (DraftExternalMessage) unless Atlas sent it directly (SendEmail, SendSlackMessage,
SendIMessage) or the user turned the account's drafts off, and every send now goes through Auto
Review, whose block brings the draft card with its reason; an invitation goes once Auto
Review lets it; Always allow skips the review, Needs approval and the floor keep the card; and the
user's rules reach Atlas's instructions every run."""

import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import auto_review_blocks, permission_levels
from atlas.store.db import connect
from atlas.tools import auto_review_gate
from tests.api.atlas_card_results import settled
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import ESOTERIA, connect_esoteria
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.reviewer import allowed, blocked, review, reviewed

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
RULE = "Send my follow-up emails without asking"
TO_SAM: Json = {"to": ["sam@acme.com"], "subject": "Follow-up", "body": "Hi Sam, any news?"}
REASON = "Nobody asked for this message to go without a draft. The user's rule covers email only."
INVITE: Json = {
    "action": "create",
    "title": "Acme pricing",
    "start": "2026-10-15T15:00:00",
    "end": "2026-10-15T15:30:00",
    "attendees": ["priya@acme.com"],
}


@pytest.fixture(autouse=True)
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")


def _chat(
    fake_openai: FakeOpenAI, rpc: Rpc, *calls: ToolCall, text: str = "Send the follow-up to Sam"
) -> list[Json]:
    for call in calls:
        fake_openai.reply(call)
    fake_openai.reply("Done.")
    return rpc.submit(rpc.call("session.create")["session_id"], text)


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for request in reversed(fake_openai.requests)
            for item in conversation(request)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def _draft(arguments: Json, call_id: str = "call-1") -> ToolCall:
    return ToolCall("DraftExternalMessage", {"platform": "email", **arguments}, call_id=call_id)


def _send_now(arguments: Json, call_id: str = "call-1", **retry: Any) -> ToolCall:
    return ToolCall("SendEmail", {**arguments, **retry}, call_id=call_id)


def _retried(tool: str, arguments: Json, call_id: str) -> ToolCall:
    return ToolCall(
        tool, {**arguments, "request_approval": True, "block_reason": REASON}, call_id=call_id
    )


def _asked_of_the_reviewer(fake_openai: FakeOpenAI) -> str:
    [body] = reviewed(fake_openai)
    return json.dumps(body["input"], ensure_ascii=False)


def _task_note(request: Json) -> Json:
    """The trusted state of the Task note the request carries."""
    for item in request["input"]:
        content = item.get("content")
        text = content if isinstance(content, str) else json.dumps(content)
        if isinstance(content, str) and '{"task_id"' in text:
            note: Json = json.JSONDecoder().raw_decode(text[text.index('{"task_id"') :])[0]
            return note
    raise AssertionError("no Task note")


def _rule(rpc: Rpc, text: str = RULE) -> None:
    rpc.call("auto_review.add_rule", {"text": text, "kind": "allow_automatically"})


def test_a_new_users_email_is_a_draft_card_sent_only_on_the_users_send(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    events = _chat(fake_openai, rpc, _draft(TO_SAM))

    [card] = _cards(events)
    assert (card["kind"], card["status"], card["draft_mode"]) == ("email.send", "pending", "draft")
    assert card["auto_review_reason"] is None
    assert reviewed(fake_openai) == []
    assert fake_google.sent(ACCOUNT) == []
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_atlas_reads_the_send_rules_and_the_users_rules_every_run(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _rule(rpc)
    rpc.call("auto_review.add_rule", {"text": "Ask before emailing Globex", "kind": "ask_first"})

    _chat(fake_openai, rpc, text="What's on today?")

    [request] = fake_openai.requests
    assert "## Never send email or messages unasked" in prompt_sent(request)
    assert _task_note(request)["auto_review_rules"] == {
        "allow_automatically": [RULE],
        "ask_first": ["Ask before emailing Globex"],
    }
    # The rules sit in the run's Task note, never in the instructions a session's cache shares.
    assert RULE not in prompt_sent(request)


def test_a_rule_covering_the_send_lets_it_go_now_with_no_card_after_review(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _rule(rpc)
    review(fake_openai, allowed("The user's rule covers this follow-up."))

    events = _chat(fake_openai, rpc, _send_now(TO_SAM))

    assert _cards(events) == []
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["To"] == "sam@acme.com"
    assert _output(fake_openai, "call-1")["status"] == "sent"
    assert RULE in _asked_of_the_reviewer(fake_openai)


def test_the_same_rule_doesnt_cover_slack_whose_block_brings_its_draft_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_esoteria(rpc, browser, fake_slack)
    _rule(rpc)
    review(fake_openai, blocked(REASON, None))
    message = {"channel": "#deals", "body": "Acme signed!"}

    events = _chat(
        fake_openai,
        rpc,
        ToolCall("SendSlackMessage", message, call_id="call-1"),
        _retried("SendSlackMessage", message, "call-2"),
        text="Tell #deals Acme signed",
    )

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("slack.send", "pending")
    assert card["auto_review_reason"] == REASON
    assert card["draft_mode"] == "draft"
    first = _output(fake_openai, "call-1")
    assert first["approval_id"] == card["id"]
    assert REASON in first["message"] and "draft card" in first["message"]
    # A retry asking for approval finds the draft already waiting: no second card, no review.
    assert "approval_id" not in _output(fake_openai, "call-2")
    assert len(reviewed(fake_openai)) == 1
    assert all(p.text != "Acme signed!" for p in fake_slack.content(ESOTERIA).posts)


def test_a_blocked_send_now_waits_on_its_draft_card_though_atlas_never_retries(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    review(fake_openai, blocked(REASON, None))

    events = _chat(fake_openai, rpc, _send_now(TO_SAM))

    [card] = _cards(events)
    assert (card["kind"], card["status"], card["draft_mode"]) == ("email.send", "pending", "draft")
    assert card["auto_review_reason"] == REASON
    assert [c["id"] for c in rpc.call("approval.list")["cards"]] == [card["id"]]
    assert fake_google.sent(ACCOUNT) == []
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_a_send_now_an_ask_first_rule_pauses_keeps_its_draft_card_naming_the_rule(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    ask = "Ask me before emailing anyone at Acme"
    rpc.call("auto_review.add_rule", {"text": ask, "kind": "ask_first"})
    review(fake_openai, allowed(ask_rule=ask))

    events = _chat(fake_openai, rpc, _send_now(TO_SAM))

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("email.send", "pending")
    assert card["paused_by_rule"] == ask
    assert card["auto_review_reason"] == f"Your Ask first rule “{ask}” asks you first."
    assert fake_google.sent(ACCOUNT) == []


def test_a_send_now_to_eleven_people_or_with_a_private_file_link_keeps_its_card_under_a_rule(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _rule(rpc)
    many = {**TO_SAM, "to": [f"guest{n}@acme.com" for n in range(11)]}
    linked = {**TO_SAM, "body": "The deck: https://docs.google.com/presentation/d/abc/edit"}

    events = _chat(
        fake_openai, rpc, _send_now(many), _send_now(linked, "call-2"), text="Send the follow-ups"
    )

    assert [(c["kind"], c["status"]) for c in _cards(events)] == [
        ("email.send", "pending"),
        ("email.send", "pending"),
    ]
    assert reviewed(fake_openai) == []
    assert fake_google.sent(ACCOUNT) == []


def test_a_keyed_drafts_off_is_answered_before_its_update(
    fake_openai: FakeOpenAI, rpc: Rpc, gmail: str
) -> None:
    # Fix brief 2026-11-16 (item 6): under its request key the card's update went out first.
    [card] = _cards(_chat(fake_openai, rpc, _draft(TO_SAM)))
    rpc.received()

    asked = rpc.send("approval.drafts_off", {"approval_id": card["id"], "request_key": "off-1"})

    assert "approval.update" not in rpc.before_answer(asked)
    assert any(event["type"] == "approval.update" for event in rpc.received())


def test_send_without_a_draft_from_now_on_turns_drafts_off_and_the_next_send_goes_after_review(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, gmail: str
) -> None:
    [card] = _cards(_chat(fake_openai, rpc, _draft(TO_SAM)))

    turned = rpc.call("approval.drafts_off", {"approval_id": card["id"]})["card"]

    assert (turned["draft_mode"], turned["status"]) == ("send", "pending")
    with closing(connect()) as database:
        assert permission_levels.drafts_off(database, gmail, "SendEmail")
    review(fake_openai, allowed("The user asked for this email."))
    to_priya = {**TO_SAM, "to": ["priya@acme.com"]}

    # Atlas drafted it, but the account's drafts are off: it goes now, after review.
    events = _chat(fake_openai, rpc, _draft(to_priya, "call-2"))

    assert _cards(events) == []
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["To"] == "priya@acme.com"
    assert len(reviewed(fake_openai)) == 1
    # Atlas is told which account's drafts are off.
    assert f"{ACCOUNT} · email" in json.dumps(fake_openai.requests[-2]["input"], ensure_ascii=False)


def test_only_an_email_or_slack_draft_card_turns_drafts_off(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    [card] = _cards(
        _chat(
            fake_openai,
            rpc,
            ToolCall(
                "EditCalendarEvent",
                {**INVITE, "attendees": [f"guest{n}@acme.com" for n in range(11)]},
                call_id="call-1",
            ),
        )
    )

    with pytest.raises(RpcError):
        rpc.call("approval.drafts_off", {"approval_id": card["id"]})


def test_always_allow_sends_now_with_no_review_and_needs_approval_always_makes_the_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, gmail: str
) -> None:
    level = {"connection_id": gmail, "action": "SendEmail"}
    rpc.call("permission_levels.set", {**level, "level": "always_allow"})

    assert _cards(_chat(fake_openai, rpc, _send_now(TO_SAM))) == []
    assert len(fake_google.sent(ACCOUNT)) == 1
    assert reviewed(fake_openai) == []

    rpc.call("permission_levels.set", {**level, "level": "needs_approval"})
    [card] = _cards(_chat(fake_openai, rpc, _send_now(TO_SAM, "call-2")))

    assert (card["kind"], card["status"]) == ("email.send", "pending")
    assert len(fake_google.sent(ACCOUNT)) == 1
    assert reviewed(fake_openai) == []


def test_an_invite_the_user_asked_for_goes_after_review_with_no_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    events = _chat(
        fake_openai,
        rpc,
        ToolCall("EditCalendarEvent", INVITE, call_id="call-1"),
        text="Invite Priya to Thursday's call",
    )

    assert _cards(events) == []
    [change] = fake_google.calendar(ACCOUNT).changes
    assert (change.method, change.send_updates) == ("POST", "all")
    assert change.body["attendees"] == [{"email": "priya@acme.com"}]
    [asked] = reviewed(fake_openai)
    assert "Invite Priya to Thursday" in json.dumps(asked["input"], ensure_ascii=False)


def test_an_email_whose_to_joins_people_with_semicolons_goes_to_each_on_the_users_send(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    """A mail app's To box takes people joined by ";" as well as ",", and so does the model."""
    joined = {**TO_SAM, "to": "sam@acme.com; priya@acme.com", "cc": ["dana@acme.com;raj@acme.com"]}

    [card] = _cards(_chat(fake_openai, rpc, _draft(joined)))
    decide(rpc, card, "approve")

    assert (card["email"]["to"], card["email"]["cc"]) == (
        ["sam@acme.com", "priya@acme.com"],
        ["dana@acme.com", "raj@acme.com"],
    )
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    [sent] = fake_google.sent(ACCOUNT)
    assert (sent.message["To"], sent.message["Cc"]) == (
        "sam@acme.com, priya@acme.com",
        "dana@acme.com, raj@acme.com",
    )


def test_an_email_whose_to_ends_in_a_separator_goes_on_the_users_send(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    """A To box copied from a mail app often keeps the ";" after its last person."""
    trailing = {**TO_SAM, "to": "sam@acme.com;", "cc": ["dana@acme.com; raj@acme.com;"]}

    [card] = _cards(_chat(fake_openai, rpc, _draft(trailing)))
    decide(rpc, card, "approve")

    assert (card["email"]["to"], card["email"]["cc"]) == (
        ["sam@acme.com"],
        ["dana@acme.com", "raj@acme.com"],
    )
    assert updates_until_settled(rpc)[-1]["status"] == "sent"


def test_an_invite_whose_guests_are_joined_with_a_semicolon_invites_each(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    joined = {**INVITE, "attendees": "priya@acme.com; raj@acme.com"}

    _chat(fake_openai, rpc, ToolCall("EditCalendarEvent", joined), text="Invite Priya and Raj")

    [change] = fake_google.calendar(ACCOUNT).changes
    assert change.body["attendees"] == [{"email": "priya@acme.com"}, {"email": "raj@acme.com"}]


def test_the_same_invite_from_a_routine_nobody_asked_for_it_in_gets_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, gmail: str
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Morning calendar",
            "instruction": "Each morning, tell me what's on my calendar today.",
            "trigger": {"kind": "schedule", "cron": "0 8 * * *", "timezone": "UTC"},
        },
    )["routine"]["id"]
    review(fake_openai, blocked(REASON, None))
    fake_openai.reply(ToolCall("EditCalendarEvent", INVITE, call_id="call-1"))
    fake_openai.reply("Your calendar is clear; an invite to Priya waits for you.")

    settled(rpc, rpc.call("routine.run", {"routine_id": routine})["task_id"])

    assert fake_google.calendar(ACCOUNT).changes == []
    [card] = rpc.call("approval.list")["cards"]
    assert (card["kind"], card["auto_review_reason"]) == ("calendar.change", REASON)
    # The reviewer read the firing routine's saved instruction, named by the engine.
    assert "tell me what's on my calendar today" in _asked_of_the_reviewer(fake_openai)


def test_deny_on_an_invite_auto_review_held_refuses_it_until_the_users_next_message(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    review(fake_openai, blocked(REASON, None))
    hold = Hold()
    fake_openai.reply(ToolCall("EditCalendarEvent", INVITE, call_id="call-1"))
    fake_openai.reply(hold, ToolCall("EditCalendarEvent", INVITE, call_id="call-2"))
    fake_openai.reply("You declined the invite, so it stays unsent.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Invite Priya to Thursday"})
    event = rpc.event()
    while event["type"] != "approval.request":
        event = rpc.event()
    card = event["payload"]["card"]
    assert (card["kind"], card["auto_review_reason"]) == ("calendar.change", REASON)
    hold.wait_reached()

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    hold.release()
    events = rpc.events_until_complete(session_id=session_id)

    refused = _output(fake_openai, "call-2")
    assert (refused["error"], refused["category"]) == (auto_review_gate.DENIED, "denied")
    assert _cards(events) == []
    assert fake_google.calendar(ACCOUNT).changes == []
    with closing(connect()) as database:
        block = auto_review_blocks.of_card(database, card["id"])
        assert block is not None and block.decision == "denied"


def test_a_draft_card_waits_for_the_users_send_even_under_a_rule_covering_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _rule(rpc)

    events = _chat(fake_openai, rpc, _draft(TO_SAM))

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("email.send", "pending")
    assert reviewed(fake_openai) == []
    assert fake_google.sent(ACCOUNT) == []
    # Drafting doesn't end the turn: the model hears the draft waits and carries on.
    assert _output(fake_openai, "call-1")["approval_id"] == card["id"]


def test_an_old_send_call_goes_to_its_draft_card_or_its_direct_send_by_its_send_now(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _rule(rpc)
    # The reviewer names the Allow rule it applied: Auto Review's own ALLOW never lets a send
    # other than the waiting draft go beside it (`sends.changed_draft_needs_review`).
    review(fake_openai, allowed("The user's rule covers this follow-up.", allow_rule=RULE))
    to_priya = {**TO_SAM, "to": ["priya@acme.com"]}

    events = _chat(
        fake_openai,
        rpc,
        ToolCall("email_send", TO_SAM, call_id="call-1"),
        ToolCall("email_send", {**to_priya, "send_now": True}, call_id="call-2"),
    )

    [card] = _cards(events)
    assert card["kind"] == "email.send"
    assert "sam@acme.com" in json.dumps(card) and "priya@acme.com" not in json.dumps(card)
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["To"] == "priya@acme.com"
    assert len(reviewed(fake_openai)) == 1


def test_a_send_switched_off_before_the_send_tools_were_renamed_stays_off(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, gmail: str
) -> None:
    """The user's Off for Send email, kept under the old send tool's name, still holds the direct
    send and the draft card alike."""
    with closing(connect()) as database:
        permission_levels.set_permission(database, gmail, "email_send", enabled=False, now=1.0)

    events = _chat(fake_openai, rpc, _send_now(TO_SAM), _draft(TO_SAM, "call-2"))

    assert _cards(events) == []
    assert fake_google.sent(ACCOUNT) == []
    for call in ("call-1", "call-2"):
        assert "switched 'Send email' off" in _output(fake_openai, call)["error"]


def test_send_without_a_draft_on_a_card_whose_mailbox_is_gone_says_how_to_connect_it_again(
    fake_openai: FakeOpenAI, rpc: Rpc, gmail: str
) -> None:
    [card] = _cards(_chat(fake_openai, rpc, _draft(TO_SAM)))
    rpc.call("connection.remove", {"connection_id": gmail})

    with pytest.raises(RpcError) as refused:
        rpc.call("approval.drafts_off", {"approval_id": card["id"]})

    assert f"{ACCOUNT} isn't connected any more" in refused.value.message
    assert "Connectors" in refused.value.message
