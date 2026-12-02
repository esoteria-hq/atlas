"""Connection assessment refreshes actual data after queue delays and preserves handled review."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options():
    return {"observe_sources": True}


def test_a_queued_connection_review_refreshes_actual_mail_before_document_judgment(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    paths.config_file().write_text("execution:\n  active_tasks: 1\n")
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "review-thread",
            sender="Customer <buyer@acme.com>",
            subject="Budget review",
            text="The budget is not yet decided.",
            received=int(clock().timestamp() * 1000),
        )
    )
    hold = Hold()
    fake_openai.reply(hold, "The requested work finished.")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Finish the current work."})
    hold.wait_reached()
    try:
        identifier = connect_google(rpc, browser, fake_google, "rep@acme.com")
        deadline = time.monotonic() + HANG_GUARD
        while not any(
            task["status"] == "ready" and task["session_id"] != session
            for task in rpc.call("task.list")["tasks"]
        ):
            assert time.monotonic() < deadline
            time.sleep(0.02)
        fake_google.mailbox("rep@acme.com").add(
            Mail(
                "review-thread",
                sender="Customer <buyer@acme.com>",
                subject="Budget review",
                text="The latest approved customer budget is USD 18,000.",
                received=int(clock().timestamp() * 1000),
            )
        )
        fake_openai.reply("The current connected data was reviewed quietly.")
    finally:
        hold.release()
    while len(fake_openai.requests) < 2 or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    current = str(fake_openai.requests[-1]["input"])
    assert "latest approved customer budget is USD 18,000" in current
    assert "complete_history" in current and "false" in current
    assert identifier in current
    assert rpc.call("execution.list")["cards"] == []


def test_device_connection_review_reads_real_notes_then_keeps_the_missing_term_for_later(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.api.fake_mac import mac_on_the_line
    from tests.api.model_calls import wait_calls
    from tests.api.test_device_notes import ACME_NOTE
    from tests.fakes.fake_openai import ToolCall

    fake_openai.reply(ToolCall("MacReadNotes", {"query": "Acme"}))
    fake_openai.reply(ToolCall("MacReadNotes", {"note_id": ACME_NOTE["id"]}))
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            {
                "action": "add",
                "goal_key": "note-pilot",
                "text": "Prepare Acme pilot proposal.",
                "done_when": "Pilot proposal accepted.",
                "next": "Prepare the proposal with its missing term.",
                "waiting_on": "user",
                "check_at": clock().timestamp() + 86400,
                "evidence": (
                    "Current Acme note contains the proposal promise but no agreed pilot term."
                ),
            },
        )
    )
    fake_openai.reply("The Acme pilot proposal waits on its term; its Open item comes back to it.")
    with mac_on_the_line(client, "apple_notes") as mac:
        ask = mac.next_ask()
        assert ask["method"] == "notes.search"
        mac.answer(ask, {"notes": [ACME_NOTE], "more": False})
        ask = mac.next_ask()
        assert ask["method"] == "notes.read"
        note = {key: value for key, value in ACME_NOTE.items() if key not in {"snippet", "locked"}}
        mac.answer(
            ask,
            {
                "note": {
                    **note,
                    "text": "I promised Acme a pilot proposal. Pilot term is not yet agreed.",
                }
            },
        )
        wait_calls(rpc, fake_openai, 4)
        # A Connection assessment never asks: the missing term stays an Open item for later.
        assert "AskUserQuestion" not in {t.get("name") for t in fake_openai.requests[0]["tools"]}
        assert "Pilot term is not yet agreed" in str(fake_openai.requests[-1]["input"])
        assert "device:mac-1" in str(fake_openai.requests[0]["input"])
        assert not any(card["needs_you"] for card in rpc.call("execution.list")["cards"])
    before = len(fake_openai.requests)
    with mac_on_the_line(client, "apple_notes"):
        time.sleep(0.7)
        assert len(fake_openai.requests) == before


def test_key_connection_is_assessed_without_exposing_its_key_or_repeating_on_renewal(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
) -> None:
    from tests.api.model_calls import wait_calls
    from tests.api.test_ws_instantly_connections import KEY, add_key
    from tests.fakes.fake_openai import ToolCall

    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=KEY)
    fake_openai.reply(ToolCall("ListInstantlyCampaigns", {}))
    fake_openai.reply("Actual campaign data is currently empty; no useful result.")
    added = add_key(rpc)
    wait_calls(rpc, fake_openai, 2)
    output = next(
        json.loads(part["output"])
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert output["campaigns"] == [] and output["workspace"] == "Acme Outbound"
    assert KEY not in str(fake_openai.requests)
    assert "instantly" in str(fake_openai.requests[0]["input"])
    before = len(fake_openai.requests)
    assert add_key(rpc)["connection"]["id"] == added["connection"]["id"]
    time.sleep(0.7)
    assert len(fake_openai.requests) == before
    assert rpc.call("execution.list")["cards"] == []
