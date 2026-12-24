"""Steering a running Subagent goes with no Auto Review check, while setting a saved routine going
again is checked as routine writes are, over /ws with a scripted reviewer."""

import json
from typing import Any

import pytest

from atlas.harness import delegation
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import blocked, fail_reviews, proposed, review, reviewed
from tests.fakes.side_calls import is_side_call

type Json = dict[str, Any]

REASON = "This sets the routine going though nobody asked for that."


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _output(body: Json, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for item in conversation(body)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def _tip(rpc: Rpc) -> Json:
    return rpc.call(
        "routine.save",
        {
            "name": "Friday tip",
            "instruction": "Send me a tip",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 5", "timezone": "UTC"},
        },
    )["routine"]


def _receipts(rpc: Rpc) -> list[Json]:
    records = rpc.call("trail.list", {"kind": "did"})["records"]
    return [record for record in records if not record["answer"]]


def test_a_steer_reaches_the_subagent_with_no_review_even_when_reviews_fail(
    fake_openai: FakeOpenAI, rpc: Rpc, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(delegation, "READ_WITHIN_SECONDS", 0)
    fake_openai.reply(
        ToolCall(
            "Task",
            {"subagent_type": "executor", "description": "Subagent", "prompt": "Compare renewals"},
        ),
        when=_parent,
    )
    fake_openai.reply("A subagent is comparing renewals.", when=_parent)
    asked = Hold()
    fake_openai.reply(asked, "Open question: which contract?", when=_child)
    fake_openai.fallback_reply("Status: done. Compared the 2027 contract.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare the renewal dates")
    asked.wait_reached()
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    steer = {"subagent_id": child["id"], "message": "Use the 2027 contract."}
    fail_reviews(fake_openai)
    fake_openai.reply(ToolCall("MessageSubagent", steer, call_id="steer-1"), when=_parent)
    fake_openai.reply("I pointed it at the 2027 contract.", when=_parent)
    fake_openai.fallback_reply("Done.", when=_parent)
    rpc.submit(session, "Tell it to use the 2027 contract")
    asked.release()
    rpc.events_until_complete(session_id=session)

    assert reviewed(fake_openai) == []
    parent = [r for r in fake_openai.requests if _parent(r)][-1]
    assert "error" not in _output(parent, "steer-1")
    assert rpc.call("approval.list")["cards"] == []
    assert any(
        "Use the 2027 contract." in str(conversation(r)) for r in fake_openai.requests if _child(r)
    )


def test_resuming_a_routine_is_reviewed_and_leaves_a_receipt_while_pausing_one_is_not(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = _tip(rpc)
    fake_openai.reply(ToolCall("UpdateRoutine", {"id": routine["id"], "action": "pause"}))
    fake_openai.reply("Paused.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Pause my Friday tip")
    assert reviewed(fake_openai) == []

    resume = {"id": routine["id"], "action": "resume"}
    fake_openai.reply(ToolCall("UpdateRoutine", resume))
    fake_openai.reply("Resumed.")
    rpc.submit(session, "Resume it")

    [body] = reviewed(fake_openai)
    assert (proposed(body)["tool"], proposed(body)["arguments"]) == ("UpdateRoutine", resume)
    assert rpc.call("routine.list")["routines"][0]["enabled"] is True
    [receipt] = _receipts(rpc)
    assert receipt["text"] == "Resumed the routine “Friday tip”"
    assert receipt["went_without_card"] is False


def test_a_blocked_run_now_waits_on_its_card_whose_allow_has_the_run_make_it_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = _tip(rpc)
    run_now = {"id": routine["id"], "action": "run"}
    review(fake_openai, blocked(REASON, None), blocked(REASON, None))
    fake_openai.reply(ToolCall("UpdateRoutine", run_now, call_id="call-1"))
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {**run_now, "request_approval": True, "block_reason": REASON},
            call_id="call-2",
        )
    )
    fake_openai.reply("It waits for your Allow.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Tidy my routines")

    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert (card["kind"], card["status"]) == ("auto_review.action", "pending")

    decide(rpc, card, "approve")

    done = updates_until_settled(rpc)[-1]
    assert done["status"] == "sent"
