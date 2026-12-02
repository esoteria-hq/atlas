"""A draft card's Allow these recipients, Grok Bot's way: chosen in its Needs approval menu, it
rides with the user's Send (`allow_recipients`) and is saved to Allow automatically only once the
send went; a send that didn't go drops it, and the card says which
(`.scratch/card-parity/issues/07-draft-card.md`)."""

import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
TO_SAM: Json = {"to": ["sam@acme.com"], "subject": "Follow-up", "body": "Hi Sam, any news?"}
SAM_RULE = f"Send emails from {ACCOUNT} to sam@acme.com without a draft card"


@pytest.fixture(autouse=True)
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")


def _email(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json = TO_SAM) -> Json:
    fake_openai.reply(ToolCall("email_send", arguments))
    fake_openai.reply("It waits for your Send.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "Email Sam a follow-up")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    # Atlas's answer once the send settles and wakes it.
    fake_openai.reply("Done.")
    return card


def _send(rpc: Rpc, card: Json, **more: Any) -> Json:
    return rpc.call(
        "approval.decide",
        {"approval_id": card["id"], "decision": "approve", "allow_recipients": True, **more},
    )["card"]


def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not check():
        assert time.monotonic() < deadline, "it never happened"
        time.sleep(0.05)


_SEEN: dict[str, Json] = {}


def _card(rpc: Rpc, card_id: str) -> Json:
    """The card as the newest approval event told it, else as `approval.list` lists it."""
    for event in rpc.received():
        if (told := event.get("payload", {}).get("card")) and told.get("id") == card_id:
            _SEEN[card_id] = told
    listed = [c for c in rpc.call("approval.list")["cards"] if c["id"] == card_id]
    return _SEEN.get(card_id) or listed[0]


def _allow_automatically(rpc: Rpc) -> list[str]:
    return [rule["text"] for rule in rpc.call("auto_review.read")["allow_automatically"]]


def test_the_rule_rides_with_send_and_is_added_once_the_email_went(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    card = _email(fake_openai, rpc)

    decided = _send(rpc, card)

    assert decided["draft_rule_outcome"] in ("on_send", "added")
    _until(lambda: _card(rpc, card["id"])["status"] == "sent")
    assert len(fake_google.sent(ACCOUNT)) == 1
    assert _allow_automatically(rpc) == [SAM_RULE]
    [rule] = rpc.call("auto_review.read")["allow_automatically"]
    assert (rule["source"], rule["text_source"]) == ("draft_card", "RECIPIENTS_RULE")
    assert _card(rpc, card["id"])["draft_rule_outcome"] == "added"


def test_a_send_that_didnt_go_drops_the_rule_and_the_card_says_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    card = _email(fake_openai, rpc)
    fake_google.refuse_gmail(ACCOUNT, 400)

    _send(rpc, card)

    _until(lambda: _card(rpc, card["id"])["status"] in ("failed", "unknown"))
    _until(lambda: _card(rpc, card["id"])["draft_rule_outcome"] == "not_sent")
    assert fake_google.sent(ACCOUNT) == []
    assert _allow_automatically(rpc) == []


def test_send_without_the_choice_saves_no_rule(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    card = _email(fake_openai, rpc)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})

    _until(lambda: _card(rpc, card["id"])["status"] == "sent")
    assert _allow_automatically(rpc) == []
    assert _card(rpc, card["id"])["draft_rule_outcome"] is None


def test_a_spoken_send_cant_carry_the_rule_and_nothing_is_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    card = _email(fake_openai, rpc)

    with pytest.raises(RpcError):
        _send(rpc, card, by="spoken")

    assert _card(rpc, card["id"])["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []
    assert _allow_automatically(rpc) == []


def test_a_card_that_offers_no_rule_refuses_the_choice_and_nothing_is_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    invite: Json = {
        "action": "create",
        "title": "Acme pricing",
        "start": "2026-10-15T15:00:00",
        "end": "2026-10-15T15:30:00",
        # More guests than the floor lets go, so it waits on its card.
        "attendees": [f"guest{n}@acme.com" for n in range(11)],
    }
    fake_openai.reply(ToolCall("calendar_change", invite))
    fake_openai.reply("It waits for you.")
    events = rpc.submit(rpc.call("session.create")["session_id"], "Invite them all")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]

    with pytest.raises(RpcError):
        _send(rpc, card)

    assert _card(rpc, card["id"])["status"] == "pending"


def test_a_full_allow_list_refuses_the_choice_before_anything_is_sent(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    card = _email(fake_openai, rpc)
    for n in range(20):
        rpc.call(
            "auto_review.add_rule",
            {"text": f"Email person{n}@acme.com without asking", "kind": "allow_automatically"},
        )

    with pytest.raises(RpcError):
        _send(rpc, card)

    assert _card(rpc, card["id"])["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []


def test_the_rule_shown_for_edited_recipients_is_the_one_saved_after_that_send(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    card = _email(fake_openai, rpc)
    edits = {"to": ["sam@acme.com"], "cc": ["priya@acme.com"]}

    shown = rpc.call("approval.send_rule", {"approval_id": card["id"], "edits": edits})["rule"]
    _send(rpc, card, edits=edits)

    assert shown == (
        f"Send emails from {ACCOUNT} to sam@acme.com and priya@acme.com without a draft card"
    )
    _until(lambda: _card(rpc, card["id"])["status"] == "sent")
    assert _allow_automatically(rpc) == [shown]


def test_recipients_past_the_floor_have_no_rule_to_show_and_say_why(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    card = _email(fake_openai, rpc)
    many = {"to": [f"guest{n}@acme.com" for n in range(11)]}

    shown = rpc.call("approval.send_rule", {"approval_id": card["id"], "edits": many})

    assert shown == {"rule": None, "why_not": "more than 10 people"}
    assert _card(rpc, card["id"])["status"] == "pending"
