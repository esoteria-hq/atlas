"""An approved card whose carrying out breaks makes the Atlas card whose work prepared it stuck,
saying so, and tells the user once (the card itself ends at once: `test_ws_approvals.py`); one
whose send carried its card stamp is looked for first, the card saying Atlas is checking."""

import time
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def test_an_atlas_cards_broken_send_makes_that_card_stuck_and_tells_the_rep_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def breaks(*_args: object) -> None:
        raise RuntimeError("a bug in Atlas")

    monkeypatch.setattr("atlas.approvals.approvals.execute", breaks)
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
            call_id="send",
        )
    )
    fake_openai.reply("Prepared the follow-up for review.")
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["reviews"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [draft] = rpc.call("approval.list")["cards"]
    before = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    rpc.call("notification.ack", {"device_id": "mac", "ids": [n["id"] for n in before]})
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    deadline = time.monotonic() + HANG_GUARD
    while not (card := rpc.call("execution.get", {"task_id": cards[0]["id"]})["card"])[
        "stuck_reason"
    ]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [review] = card["reviews"]
    assert review["status"] == "unknown"
    assert card["needs_you"] is True
    assert card["stuck_fix"] == "try_again"
    assert card["stuck_reason"] == (
        f"Atlas ran into a problem carrying out “{draft['summary']}”."
        " Atlas can't tell whether it went: check your Sent folder."
    )
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert notice["execution_id"] == cards[0]["id"]
    assert notice["kind"] == "stuck"
    assert notice["heading"] == cards[0]["title"]
    assert fake_google.sent(mailbox) == []


def test_an_atlas_cards_stamped_send_that_broke_shows_atlas_checking_not_stuck(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def breaks(*_args: object) -> str:
        raise RuntimeError("a bug in Atlas")

    # It breaks once the email carries its card stamp, as it is handed to Gmail.
    monkeypatch.setattr("atlas.connections.mail.send", breaks)
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
            call_id="send",
        )
    )
    fake_openai.reply("Prepared the follow-up for review.")
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["reviews"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [draft] = rpc.call("approval.list")["cards"]
    rpc.call("approval.decide", {"approval_id": draft["id"], "decision": "approve"})
    deadline = time.monotonic() + HANG_GUARD
    while not any("in:sent" in r.url.params.get("q", "") for r in fake_google.gmail_reads(mailbox)):
        assert time.monotonic() < deadline
        time.sleep(0.02)

    # Atlas is looking in Sent, and it could still land: the card says so, and nothing is stuck.
    card = rpc.call("execution.get", {"task_id": cards[0]["id"]})["card"]
    [review] = card["reviews"]
    assert (review["status"], review["checking"], review["problem"]) == ("unknown", True, None)
    assert not card["stuck_reason"]
    # Past when the send could still land and Gmail's search still not list it.
    clock.now += timedelta(minutes=5)

    deadline = time.monotonic() + HANG_GUARD
    while (card := rpc.call("execution.get", {"task_id": cards[0]["id"]})["card"])["reviews"][0][
        "status"
    ] == "unknown":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [review] = card["reviews"]
    assert (review["status"], review["problem"]) == (
        "failed",
        "Atlas looked in your Sent folder and it isn't there, so it didn't go.",
    )
    assert fake_google.sent(mailbox) == []
