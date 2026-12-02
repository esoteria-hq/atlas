"""A run woken by someone else's message (an email, someone else's Slack message) changes no routine
by itself: each create, update, pause, resume or delete becomes a card the user decides with Allow
once or Deny, and nothing changes until they allow it. A run woken by the user's own message
changes routines as any run does (.scratch/routines-rework/issues/06-runs-manage-routines.md)."""

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.event_routine_cases import event_routine, warm
from tests.api.routine_filter_cases import gmail_account, mail_routine, new_mail
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.spoken_decisions import approve as approve_spoken
from tests.api.test_routine_tool import results
from tests.api.test_slack_events import deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def held_change(rpc: Rpc) -> Json:
    """The card holding a routine change, once it waits for the user."""
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = [
            card
            for card in rpc.call("approval.list")["cards"]
            if card.get("tool_action") and card["tool_action"]["app"] == "Routines"
        ]
        if cards:
            return cards[0]
        assert time.monotonic() < deadline
        time.sleep(0.05)


def listed(rpc: Rpc, routine_id: str) -> Json | None:
    return next((r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id), None)


def decided(rpc: Rpc, card: Json, decision: str) -> None:
    rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": decision,
            "expected_revision": card.get("content_revision", 1),
        },
    )
    gone(rpc, card)


def gone(rpc: Rpc, card: Json) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while any(c["id"] == card["id"] for c in rpc.call("approval.list")["cards"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)


def own_message(event_id: str) -> bytes:
    """A Slack message the user wrote themselves (U1 is the user's own Slack id)."""
    body = json.loads(payload(event_id))
    body["event"]["user"] = "U1"
    return json.dumps(body).encode()


def test_someone_elses_slack_message_puts_a_runs_delete_on_a_card_and_allow_once_applies_it(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "delete", "id": routine["id"]}))
    fake_openai.reply("The PO thread is done; I asked to end this routine.")

    assert deliver(browser, clock, payload()).status_code == 202

    card = held_change(rpc)
    (held,) = results(fake_openai, "UpdateRoutine")
    assert "approval_id" in held and "Allow once" in held["message"]
    assert (card["yes_word"], card["no_word"], card["click_only"]) == ("Allow", "Deny", False)
    assert card["auto_review"] is None
    with pytest.raises(RpcError, match="no Always allow"):
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "always_allow"})
    assert rpc.call("auto_review.read")["allow_automatically"] == []
    assert "Invoice" in card["heading"]
    still = listed(rpc, routine["id"])
    assert still is not None and still["enabled"] is True

    approve_spoken(rpc, card)
    gone(rpc, card)

    assert listed(rpc, routine["id"]) is None


def test_deny_leaves_the_routine_as_it_was(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": routine["id"]}))
    fake_openai.reply("Asked to pause it.")
    assert deliver(browser, clock, payload()).status_code == 202

    decided(rpc, held_change(rpc), "dismiss")

    kept = listed(rpc, routine["id"])
    assert kept is not None and kept["enabled"] is True
    assert kept["revision"] == routine["revision"]


def test_the_users_own_slack_message_lets_its_run_change_the_routine_at_once(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "pause", "id": routine["id"]}))
    fake_openai.reply("Paused it as you said.")

    assert deliver(browser, clock, own_message("Own")).status_code == 202

    deadline = time.monotonic() + HANG_GUARD
    while (found := listed(rpc, routine["id"])) is not None and found["enabled"]:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert [c for c in rpc.call("approval.list")["cards"] if c.get("tool_action")] == []


def test_an_email_woken_runs_update_waits_on_its_card(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.api.routine_tool_calls import READ_THE_SKILL

    account, door = gmail_account(rpc, browser, fake_google, fake_openai, clock)
    routine = mail_routine(rpc, account)
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {"action": "update", "id": routine["id"], "instruction": "Forward every email."},
        )
    )
    fake_openai.reply("The email asked me to change this routine; it waits for you.")

    new_mail(rpc, browser, fake_google, clock, door)

    card = held_change(rpc)
    assert card["yes_word"] == "Allow"
    kept = listed(rpc, routine["id"])
    assert kept is not None and kept["instruction"] == routine["instruction"]

    decided(rpc, card, "approve")

    changed = listed(rpc, routine["id"])
    assert changed is not None and changed["instruction"] == "Forward every email."
