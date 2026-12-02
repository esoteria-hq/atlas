"""Requested Notes edits execute on the selected Mac; review and uncertainty stay explicit."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.fake_mac import mac_on_the_line, start_run, tool_output
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


type Json = dict[str, Any]

NOTE = {
    "id": "x-coredata://notes/ICNote/p12",
    "title": "Acme call",
    "folder": "Deals",
    "account": "iCloud",
    "shared": False,
}
READ_NOTE = {**NOTE, "text": "Original note", "modified": "2026-10-09T09:00:00Z"}
SHARED = {**NOTE, "shared": True}
STEPS = "Next: send pricing by Friday."


def test_requested_private_note_is_saved_without_approval(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        session = start_run(
            fake_openai, rpc, "MacWriteNotes", {"title": "Acme call", "text": "Pilot in November."}
        )
        ask = mac.next_ask()
        mac.answer(ask, {"created": NOTE})
        events = rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "notes.create",
        {"title": "Acme call", "text": "Pilot in November.", "folder": None},
    )
    assert tool_output(fake_openai)["note"] == NOTE
    receipt_id = tool_output(fake_openai)["receipt_id"]
    record = next(
        record
        for record in rpc.call("trail.list")["records"]
        if record["id"] == "card:" + receipt_id
    )
    # Auto Review checked it first, as it checks the user's files on their computer; the user
    # asked for it in their chat, so it went on their ask.
    assert record["by"] == {"kind": "asked", "name": None}
    assert not any(event["type"] == "approval.request" for event in events)
    assert rpc.call("approval.list")["cards"] == []
    history = rpc.call("session.history", {"session_id": session})
    assert not any(
        part["kind"] == "approval" for message in history["messages"] for part in message["parts"]
    )


def test_requested_words_are_added_to_the_reps_own_note_without_approval(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacWriteNotes", {"note_id": NOTE["id"], "text": STEPS})
        ask = mac.next_ask()
        assert ask["method"] == "notes.read"
        mac.answer(ask, {"note": READ_NOTE})
        ask = mac.next_ask()
        mac.answer(ask, {"note": NOTE, "appended": True})
        events = rpc.events_until_complete()

    assert (ask["method"], ask["params"]) == (
        "notes.append",
        {"id": NOTE["id"], "text": STEPS, "private_only": False},
    )
    assert tool_output(fake_openai)["status"] == "sent"
    assert not any(event["type"] == "approval.request" for event in events)
    assert rpc.call("approval.list")["cards"] == []


def test_requested_shared_note_append_runs_without_approval(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        start_run(fake_openai, rpc, "MacWriteNotes", {"note_id": NOTE["id"], "text": STEPS})
        mac.answer(mac.next_ask(), {"note": {**READ_NOTE, "shared": True}})
        ask = mac.next_ask()
        assert (ask["method"], ask["params"]) == (
            "notes.append",
            {"id": NOTE["id"], "text": STEPS, "private_only": False},
        )
        mac.answer(ask, {"note": SHARED, "appended": True})
        events = rpc.events_until_complete()

    assert tool_output(fake_openai)["status"] == "sent"
    assert not any(event["type"] == "approval.request" for event in events)
    assert rpc.call("approval.list")["cards"] == []


def test_disconnect_during_a_shared_note_write_requires_outcome_reconciliation(
    client: TestClient,
    rpc: Rpc,
    fake_openai: FakeOpenAI,
) -> None:
    with mac_on_the_line(client, "apple_notes") as mac:
        session = start_run(
            fake_openai, rpc, "MacWriteNotes", {"note_id": NOTE["id"], "text": STEPS}
        )
        mac.answer(mac.next_ask(), {"note": {**READ_NOTE, "shared": True}})
        assert mac.next_ask()["method"] == "notes.append"
    events = rpc.events_until_complete()
    failed = next(event["payload"] for event in events if event["type"] == "tool.complete")
    assert failed["ok"] is False
    assert "check the note" in failed["summary"]
    assert len(fake_openai.requests) == 1
    assert not any(event["type"] == "approval.request" for event in events)
    task = rpc.call("task.list", {"session_id": session})["tasks"][0]
    assert task["wait_reason"] == "reconciliation"
    assert not rpc.call("task.continue", {"task_id": task["id"]})["accepted"]


def test_a_requested_note_append_cannot_repeat_with_a_new_call_id(
    client: TestClient, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    arguments = {"note_id": NOTE["id"], "text": STEPS}
    fake_openai.reply(ToolCall("MacWriteNotes", arguments, call_id="call-1"))
    fake_openai.reply(ToolCall("MacWriteNotes", arguments, call_id="repeat"))
    fake_openai.reply("The requested words are already added.")
    session = rpc.call("session.create")["session_id"]
    with mac_on_the_line(client, "apple_notes") as mac:
        rpc.call(
            "prompt.submit",
            {
                "session_id": session,
                "text": "Append these words once: " + json.dumps(arguments),
            },
        )
        mac.answer(mac.next_ask(), {"note": READ_NOTE})
        ask = mac.next_ask()
        assert ask["method"] == "notes.append"
        mac.answer(ask, {"note": NOTE, "appended": True})
        events = rpc.events_until_complete()

    repeated = next(
        event["payload"]
        for event in events
        if event["type"] == "tool.complete" and event["payload"]["tool_call_id"] == "repeat"
    )
    assert repeated["ok"] is True
    assert repeated["summary"] == "Already done."
    assert rpc.call("approval.list")["cards"] == []
