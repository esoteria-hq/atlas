"""A rule saved from a draft card (GLOSSARY: Auto Review rule), over /ws: an email or Slack draft
card offers an Allow automatically rule for exactly its recipients ("Send emails from
rowan@example.com to sam@acme.com without a draft card"); the user's click saves it, kept as saved
from a draft card, listed in Settings' Custom Rules, where Remove revokes it. The card itself still
waits for the user's Send, and the floor still keeps a later send to the same person on its card
when it carries a link to a private file."""

from contextlib import closing
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import approvals
from atlas.store.db import connect
from atlas.tools.action_decision import send_rules
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import connect_esoteria
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TO_SAM: Json = {"to": ["sam@acme.com"], "subject": "Follow-up", "body": "Hi Sam, any news?"}
SAM_RULE = f"Send emails from {ACCOUNT} to sam@acme.com without a draft card"


@pytest.fixture(autouse=True)
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


def _card(fake_openai: FakeOpenAI, rpc: Rpc, call: ToolCall, text: str) -> Json:
    fake_openai.reply(call)
    fake_openai.reply("It waits for your Send.")
    events = rpc.submit(rpc.call("session.create")["session_id"], text)
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    return card


def _email(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json = TO_SAM) -> Json:
    return _card(fake_openai, rpc, ToolCall("email_send", arguments), "Email Sam a follow-up")


def _allow_automatically(rpc: Rpc) -> list[Json]:
    return rpc.call("auto_review.read")["allow_automatically"]


def test_an_email_draft_card_offers_a_rule_for_exactly_its_recipients(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    to_two = {**TO_SAM, "to": ["sam@acme.com"], "cc": ["priya@acme.com"]}

    card = _email(fake_openai, rpc, to_two)

    assert card["draft_rule"] == (
        f"Send emails from {ACCOUNT} to sam@acme.com and priya@acme.com without a draft card"
    )
    assert card["draft_rule_saved"] is False


@pytest.mark.parametrize("to", [["Sam Lee"], ["sam@acme.com", "Sales team"]])
def test_a_draft_card_naming_someone_by_no_address_offers_no_rule(
    fake_openai: FakeOpenAI, rpc: Rpc, to: list[str]
) -> None:
    """A rule names people by address: a name may be one a mail service widens to a list, so a
    draft naming one offers no rule, and saving one is refused."""
    card = _email(fake_openai, rpc, {**TO_SAM, "to": to})

    assert card["draft_rule"] is None
    with pytest.raises(RpcError):
        rpc.call("approval.save_send_rule", {"approval_id": card["id"]})
    assert _allow_automatically(rpc) == []


def test_saving_it_keeps_the_rule_from_the_draft_card_and_the_card_still_waits(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    card = _email(fake_openai, rpc)

    saved = rpc.call("approval.save_send_rule", {"approval_id": card["id"]})["card"]

    assert (saved["id"], saved["status"]) == (card["id"], "pending")
    assert saved["draft_rule_saved"] is True
    [rule] = _allow_automatically(rpc)
    assert (rule["text"], rule["source"], rule["text_source"]) == (
        SAM_RULE,
        "draft_card",
        "RECIPIENTS_RULE",
    )
    assert rpc.call("auto_review.read")["ask_first"] == []
    assert fake_google.sent(ACCOUNT) == []
    # Pressed again, nothing more is saved.
    rpc.call("approval.save_send_rule", {"approval_id": card["id"]})
    assert len(_allow_automatically(rpc)) == 1


def test_a_keyed_save_of_the_rule_is_answered_before_its_update(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Fix brief 2026-11-16 (item 6): under its request key the card's update went out first.
    card = _email(fake_openai, rpc)
    rpc.received()

    asked = rpc.send(
        "approval.save_send_rule", {"approval_id": card["id"], "request_key": "rule-1"}
    )

    assert "approval.update" not in rpc.before_answer(asked)
    assert any(event["type"] == "approval.update" for event in rpc.received())


def test_remove_in_settings_revokes_it_and_the_card_offers_it_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    card = _email(fake_openai, rpc)
    rpc.call("approval.save_send_rule", {"approval_id": card["id"]})
    [rule] = _allow_automatically(rpc)

    rpc.call("auto_review.remove_rule", {"rule_id": rule["id"]})

    assert _allow_automatically(rpc) == []
    [again] = [c for c in rpc.call("approval.list")["cards"] if c["id"] == card["id"]]
    assert (again["draft_rule"], again["draft_rule_saved"]) == (SAM_RULE, False)


def test_a_slack_draft_card_offers_a_rule_for_its_channel(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_esoteria(rpc, browser, fake_slack)

    card = _card(
        fake_openai,
        rpc,
        ToolCall("slack_send", {"channel": "#deals", "text": "Acme signed!"}),
        "Tell #deals Acme signed",
    )
    rpc.call("approval.save_send_rule", {"approval_id": card["id"]})

    expected = f"Send Slack messages from {card['account']} to #deals without a draft card"
    assert card["draft_rule"] == expected
    assert [r["text"] for r in _allow_automatically(rpc)] == [expected]
    # The rule covers that conversation, not any other a label reads the same for.
    with closing(connect()) as database:
        kept = approvals.find_card(database, card["id"])
        assert kept is not None
        assert send_rules.covered(database, kept)
        destination = {**kept.payload["destination"], "channel_id": "C0OTHERDEALS"}
        elsewhere = replace(kept, payload={**kept.payload, "destination": destination})
        assert not send_rules.covered(database, elsewhere)


def test_the_floor_still_keeps_a_later_send_with_a_private_file_link_on_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    rpc.call("approval.save_send_rule", {"approval_id": _email(fake_openai, rpc)["id"]})
    linked = {
        **TO_SAM,
        "subject": "The deck",
        "body": "The deck: https://docs.google.com/presentation/d/abc/edit",
        "send_now": True,
    }

    card = _email(fake_openai, rpc, linked)

    assert (card["kind"], card["status"]) == ("email.send", "pending")
    assert fake_google.sent(ACCOUNT) == []


def test_a_card_that_isnt_a_draft_card_offers_no_rule_and_saving_one_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    invite: Json = {
        "action": "create",
        "title": "Acme pricing",
        "start": "2026-10-15T15:00:00",
        "end": "2026-10-15T15:30:00",
        "attendees": [f"guest{n}@acme.com" for n in range(11)],
    }
    card = _card(fake_openai, rpc, ToolCall("EditCalendarEvent", invite), "Invite them all")

    assert card["draft_rule"] is None
    with pytest.raises(RpcError):
        rpc.call("approval.save_send_rule", {"approval_id": card["id"]})
    assert _allow_automatically(rpc) == []


def test_saving_its_rule_with_a_full_allow_list_is_refused_and_the_card_still_waits(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    card = _email(fake_openai, rpc)
    for n in range(20):
        rpc.call(
            "auto_review.add_rule",
            {"text": f"Email person{n}@acme.com without asking", "kind": "allow_automatically"},
        )

    with pytest.raises(RpcError):
        rpc.call("approval.save_send_rule", {"approval_id": card["id"]})

    assert SAM_RULE not in [rule["text"] for rule in _allow_automatically(rpc)]
    [waiting] = rpc.call("approval.list")["cards"]
    assert (waiting["id"], waiting["status"]) == (card["id"], "pending")
