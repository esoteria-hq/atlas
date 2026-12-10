"""What the user asks chat or Compose to track, or mentions they have going on, becomes a private
Open item they direct, which they correct and drop there; later blockers use proactive cards."""

import json
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, task_state
from tests.waits import HANG_GUARD

SCREEN = {"app": "Mail", "title": "Customer agreement"}


def press(fake: FakeOpenAI, rpc: Rpc, args: dict[str, Any], words: str) -> dict[str, Any]:
    fake.reply(ToolCall("UpdateOpenItems", file_call(args)))
    fake.reply("Tracked the requested agreement follow-through.")
    rpc.call("compose.submit", {"instruction": words, "screen": SCREEN})
    events = rpc.events_until_complete()
    assert events[-1]["payload"]["status"] == "complete"
    return next(
        json.loads(part["output"])
        for part in reversed(fake.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )


def test_compose_creates_corrects_inspects_and_drops_one_outcome_without_a_card(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    fake_openai.reply("PO means purchase order.")
    rpc.call("compose.submit", {"instruction": "What does PO mean?", "screen": SCREEN})
    rpc.events_until_complete()
    initial = {
        "action": "add",
        "goal_key": "spoken-customer-agreement",
        "text": "Follow the signed agreement.",
        "done_when": "Signed and countersigned agreement is verified.",
        "next": "Check the current customer conversation.",
        "waiting_on": "them",
        "check_at": clock().timestamp() + 86400,
        "evidence": "Rep explicitly asked to track signatures.",
    }
    item = press(fake_openai, rpc, initial, "Track the agreement until both parties have signed.")[
        "item"
    ]
    again = press(fake_openai, rpc, initial, "Keep tracking that same agreement.")["item"]
    assert again["id"] == item["id"] and again["revision"] == 1
    changed = press(
        fake_openai,
        rpc,
        {
            "action": "advance",
            "id": item["id"],
            "expected_revision": 1,
            "text": "Customer signature received; our countersignature remains.",
            "next": "Prepare our countersignature for the rep.",
            "waiting_on": "user",
            "evidence": "Rep confirmed the customer signature, "
            "with our countersignature outstanding.",
        },
        "The customer signed; our countersignature is still needed.",
    )["item"]
    assert changed["id"] == item["id"] and changed["status"] == "open"
    seen = press(
        fake_openai, rpc, {"action": "get", "id": item["id"]}, "What remains on that agreement?"
    )
    assert seen["item"]["waiting_on"] == "user"
    assert len(seen["history"]) == 2
    dropped = press(
        fake_openai,
        rpc,
        {
            "action": "resolve",
            "id": item["id"],
            "expected_revision": 2,
            "resolution": "dropped",
            "evidence": "Rep explicitly withdrew this agreement request.",
        },
        "Drop this agreement entirely; it is no longer needed.",
    )["item"]
    assert dropped["status"] == "dropped" and dropped["check_at"] is None
    assert rpc.call("routine.list")["routines"] == []
    assert rpc.call("execution.list")["cards"] == []
    session = rpc.call("session.create")["session_id"]
    assert perform(fake_openai, rpc, session, {"action": "search"})["total"] == 0


def test_a_spoken_pending_request_later_asks_for_missing_material_on_a_card(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    item = press(
        fake_openai,
        rpc,
        {
            "action": "add",
            "goal_key": "spoken-expense-submission",
            "text": "Prepare the expense claim.",
            "done_when": "The requested expense claim is submitted.",
            "next": "Find the receipt to prepare it.",
            "waiting_on": "user",
            "check_at": clock().timestamp() + 60,
            "evidence": "Rep asked for expense preparation and follow-through in one minute.",
        },
        "Prepare this expense claim and check what is missing in one minute.",
    )["item"]
    assert rpc.call("execution.list")["cards"] == []
    fake_openai.reply(ToolCall("GetConnectorStatus", {}))
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "heading": "Send the receipt?",
                "questions": [
                    {
                        "question": "The claim structure is prepared. "
                        "The receipt is unavailable; supply it to finish.",
                        "options": ["Upload receipt", "Use another source"],
                    }
                ],
            },
        )
    )
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["needs_you"]:
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert len(cards) == 1 and cards[0]["origin"]["kind"] == "check"
    question = rpc.call("task.questions", {"task_id": cards[0]["id"]})
    assert "receipt is unavailable" in question["questions"][0]["question"]
    assert question["accepts_files"]
    session = rpc.call("session.create")["session_id"]
    state = perform(fake_openai, rpc, session, {"action": "get", "id": item["id"]})["item"]
    assert state["status"] == "open"
    assert state["monitoring"] == "active"


def _defined(request: dict[str, Any]) -> set[str]:
    return {tool["name"] for tool in request["tools"]}


def test_a_trip_mentioned_in_chat_is_kept_as_an_open_item_until_it_is_over(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    trip = {
        "action": "add",
        "goal_key": "austin-trip",
        "text": "In Austin Thursday to Sunday; the flight leaves Thursday at 7.",
        "done_when": "Back from Austin on Sunday.",
        "next": "Remind them to pack on Wednesday evening.",
        "waiting_on": "none",
        "check_at": clock().timestamp() + 3600,
        "evidence": "They said they're in Austin Thursday to Sunday, flight at 7.",
    }
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(trip)))
    fake_openai.reply("I'll keep track of the Austin trip.")
    session = rpc.call("session.create")["session_id"]
    first = len(fake_openai.requests)
    events = rpc.submit(session, "I'm in Austin Thursday to Sunday, flight's at 7.")

    assert "UpdateOpenItems" in _defined(fake_openai.requests[first])
    saved = next(
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    )["item"]
    assert saved["status"] == "open" and saved["done_when"] == "Back from Austin on Sunday."
    assert events[-1]["payload"]["status"] == "complete"
    assert rpc.call("execution.list")["cards"] == []
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": saved["id"]})))
    fake_openai.reply("Nothing to do yet for the trip.")
    before = len(fake_openai.requests)
    clock.now += timedelta(seconds=3601)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < before + 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    came_back = fake_openai.requests[before]
    assert f"Open item {saved['id']} from this chat has come due" in json.dumps(
        conversation(came_back)
    )
    assert "I'm in Austin Thursday to Sunday, flight's at 7." in json.dumps(conversation(came_back))
    check = task_state(came_back)
    assert check["user_directions"] == []
    assert [
        one["text"]
        for request in check["earlier_user_requests"]["requests"]
        for one in request["directions"]
    ] == ["I'm in Austin Thursday to Sunday, flight's at 7."]
    assert rpc.call("execution.list")["cards"] == []


def test_compose_keeps_open_items_in_its_dynamic_catalog(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    fake_openai.reply("Noted.")
    first = len(fake_openai.requests)
    started = rpc.call(
        "compose.submit", {"instruction": "I'm out of office next week.", "screen": SCREEN}
    )
    rpc.events_until_complete()

    assert "UpdateOpenItems" not in _defined(fake_openai.requests[first])
    with closing(connect()) as database:
        catalog = {tool["name"] for tool in frozen_tool_catalog(database, started["session_id"])}
    assert "UpdateOpenItems" in catalog
