"""Meaningful routine delivery through the authenticated engine socket."""

import time

from tests.api.atlas_goals import make_open_item_check
from tests.api.model_calls import deciding
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD


def test_starting_a_routine_does_not_surface_an_execution_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply(hold, "The seller now offers free shipping.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    rpc.call("routine.run", {"routine_id": routine["id"]})
    hold.wait_reached()
    try:
        assert rpc.call("execution.list")["cards"] == []
        assert rpc.call("routine.list")["routines"][0]["runs"][0]["status"] == "running"
    finally:
        hold.release()


def completed(rpc: Rpc, task_id: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = rpc.call("task.list", {"task_id": task_id})["tasks"][0]
        if task["status"] in {"completed", "failed", "waiting", "stopped"} and not deciding():
            return task
        time.sleep(0.01)
    raise AssertionError("Routine did not settle")


def test_a_run_with_nothing_to_report_finishes_quietly(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Check shipping changes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("Nothing changed.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert completed(rpc, task_id)["status"] == "completed"
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    assert rpc.call("routine.list")["routines"][0]["checks"][0]["outcome"] == "quiet"


def test_a_question_and_answer_keep_the_same_execution_card(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Shipping",
            "instruction": "Compare delivered prices",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {"questions": [{"question": "Delivery country?", "options": ["India", "Europe"]}]},
        )
    )
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert completed(rpc, task_id)["status"] == "waiting"
    assert rpc.call("execution.list")["cards"][0]["id"] == task_id
    asked = rpc.call("task.questions", {"task_id": task_id})
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": True}))
    fake_openai.reply("Delivery to India is available.")
    assert rpc.call(
        "task.answer",
        {"task_id": task_id, "question_id": asked["question_id"], "text": "India"},
    )["accepted"]
    assert completed(rpc, task_id)["status"] == "completed"
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    assert cards[0]["id"] == task_id
    assert cards[0]["answers"][0]["answer"] == "India"
    assert "(task " + task_id + "): India" in str(fake_openai.requests[-1]["input"])
