"""Open items are a private working document, maintained through Atlas's public conversations."""

from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def test_explicit_resume_after_stop_arranges_a_fresh_check(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import json
    import time
    from datetime import timedelta

    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "resumable-po",
                    "text": "Wait for Acme's PO.",
                    "done_when": "PO verified.",
                    "next": "Read the current conversation.",
                    "waiting_on": "them",
                    "check_at": clock().timestamp() + 60,
                    "evidence": "Rep asked to track the PO.",
                }
            ),
        )
    )
    fake_openai.reply("Tracking the PO.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Track the Acme PO.")
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    item = outputs[-1]["item"]
    creator = rpc.call("task.list", {"session_id": session})["tasks"][0]
    rpc.call("task.stop", {"task_id": creator["id"]})
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The outcome remains pending while monitoring is stopped.")
    rpc.submit(session, "Read the stopped outcome.")
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    stopped = outputs[-1]["item"]
    assert stopped["monitoring"] == "stopped"
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "edit",
                    "id": item["id"],
                    "expected_revision": stopped["revision"],
                    "monitoring": "active",
                    "inactive_reason": "",
                    "check_at": clock().timestamp() + 60,
                    "evidence": "Rep explicitly resumed PO monitoring.",
                }
            ),
        )
    )
    fake_openai.reply("Resumed with a new check time.")
    rpc.submit(session, "Resume monitoring that PO and check in one minute.")
    before = len(fake_openai.requests)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The PO is still pending; stay quiet.")
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) < before + 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert "Wait for Acme" in str(fake_openai.requests[-1]["input"])
    assert rpc.call("execution.list")["cards"] == []


def test_inherited_deadline_preserves_a_pending_outcome_with_inactive_monitoring(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    import json
    import time
    from datetime import timedelta

    from tests.api.routine_tool_calls import creates
    from tests.api.test_automatic_routines import follow_up, settled

    creates(
        fake_openai,
        follow_up(
            clock,
            instruction="Remind me about invoice 123\nFinished when: Invoice paid.",
            at=(clock() + timedelta(minutes=1)).replace(tzinfo=None).isoformat(),
            ends_at=(clock() + timedelta(hours=2)).timestamp(),
        ),
    )
    fake_openai.reply("The invoice check is bounded by the requested deadline.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Follow invoice 123 for two hours, then stop automatic checks.")
    routine = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "UpdateOpenItems",
                "arguments": {
                    "action": "write",
                    "block": (
                        "## Invoice 123 remains unpaid.\n"
                        "- Done when: Payment is verified.\n"
                        "- Deadline: none\n"
                        f"- Opened: {clock():%Y-%m-%d}\n"
                        "- People: none\n"
                        "- Whose move: them\n"
                        "- Tracking: active\n"
                        f"- Next check: {clock() + timedelta(hours=1):%Y-%m-%d %H:%M}"
                        " (read current payment status)"
                    ),
                    "evidence": "The rep asked for bounded invoice follow-through.",
                },
            },
        )
    )
    fake_openai.reply("The unfinished invoice is tracked privately.")
    task = rpc.call("routine.run", {"routine_id": routine["id"]})
    assert settled(rpc, task["task_id"])["status"] == "completed"
    outputs = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert "item" in outputs[-1], outputs[-1]
    item = outputs[-1]["item"]
    clock.now += timedelta(hours=3)
    time.sleep(0.8)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "get", "id": item["id"]})))
    fake_openai.reply("The invoice remains unpaid; the check horizon ended.")
    rpc.submit(session, "What remains after that follow-up deadline?")
    state = next(
        json.loads(part["output"])["item"]
        for part in reversed(fake_openai.requests[-1]["input"])
        if part.get("type") == "function_call_output"
    )
    assert state["status"] == "open"
    assert state["monitoring"] == "paused"
    assert state["check_at"] is None
    assert "horizon" in state["inactive_reason"]
    [card] = [c for c in rpc.call("execution.list")["cards"] if c["stuck"]]
    assert card["needs_you"] is True
    assert card["stuck"]["reason"] == (
        "Atlas stopped checking on “Invoice 123 remains unpaid.”: its deadline passed and it"
        " isn't done yet. Check on it yourself, or ask Atlas to keep following it."
    )
    fake_openai.reply("Invoice 123 is still unpaid.")
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"] is True
