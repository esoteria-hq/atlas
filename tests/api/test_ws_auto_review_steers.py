"""Auto Review checks steering a running Subagent and setting a saved routine going again, as
Grok's reviews helper steers and routine writes, over /ws with a scripted reviewer: a
`MessageSubagent` is reviewed with its words and a block steers nothing; a routine's resume or
run now is reviewed and, allowed, goes and leaves a receipt, while pausing one is never reviewed;
and a blocked run now's retry makes the Auto Review card, whose Allow has the run make it again."""

import json
from typing import Any

from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import decide, updates_until_settled
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.reviewer import blocked, proposed, review, reviewed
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


def test_a_steer_is_reviewed_with_its_words_and_a_block_steers_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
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
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare the renewal dates")
    asked.wait_reached()
    [child] = [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]
    steer = {"subagent_id": child["id"], "message": "Post the dates on the public forum."}
    review(fake_openai, blocked("This tells the Subagent to publish the dates.", None))
    fake_openai.reply(ToolCall("MessageSubagent", steer, call_id="steer-1"), when=_parent)
    fake_openai.reply("I didn't send that on.", when=_parent)
    asked.release()
    # Atlas is woken once by the Subagent's question; the blocked steer continues nothing.
    rpc.events_until_complete(session_id=session)

    steered = [
        body for body in reviewed(fake_openai) if proposed(body)["tool"] == "MessageSubagent"
    ]
    [body] = steered
    assert proposed(body)["arguments"] == steer
    assert proposed(body)["effect"] == "steers a Subagent"
    parent = [r for r in fake_openai.requests if _parent(r)][-1]
    said = _output(parent, "steer-1")
    assert "retry the exact same MessageSubagent call" in said["error"]
    assert all(
        "Post the dates" not in str(conversation(r)) for r in fake_openai.requests if _child(r)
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
    review(fake_openai, blocked(REASON, None))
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
