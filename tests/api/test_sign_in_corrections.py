"""Fresh rep direction is accepted during sign-in without handing the private Screen back."""

import time

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Json, Rpc, RpcError
from tests.api.tool_runs import in_computer_use
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def test_rep_can_correct_a_sign_in_wait_without_releasing_private_control(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    name_cloud_computer()
    start = {
        "subagent_type": "computerUse",
        "description": "CRM prices",
        "prompt": "Compare public CRM prices on their sites.",
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start), when=chat)
    fake_openai.reply(
        "Status: blocked\nThe CRM's pricing page asks for a sign-in.", when=in_computer_use
    )
    fake_openai.reply(ToolCall("RequestTakeOver", {"reason": "Sign in"}), when=chat)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Compare public CRM prices")
    deadline = time.monotonic() + HANG_GUARD
    waiting: Json = {}
    while waiting.get("wait_reason") != "sign-in":
        assert time.monotonic() < deadline
        time.sleep(0.05)
        waiting = rpc.call("task.list", {"session_id": session})["tasks"][0]
    rpc.call("screen.take_over", {"session_id": session, "task_id": waiting["id"]})
    fake_openai.reply(
        "I'll use the public information and leave your private screen alone.", when=chat
    )

    events = rpc.submit(session, "No sign-in is needed. Use public information instead.")

    assert events[-1]["payload"]["status"] == "complete"
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert task["id"] == waiting["id"]
    said = [body for body in fake_openai.requests if chat(body)][-1]
    assert "Use public information instead" in str(conversation(said))
    # The chat asked for the Screen: its own task is the one held.
    assert (
        fake_cloud_computer.controls.holder_of(waiting["id"]) == "rep"
    )  # allow-word: rep - its word
    assert "/screen/hand-back" not in fake_cloud_computer.paths()


def test_new_direction_does_not_bypass_an_uncertain_action_recovery(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.command(
        "make-report",
        exit_code=None,
        output="Executor restarted; outcome unknown.",
        status="unknown",
    )
    fake_openai.reply(ToolCall("Shell", {"command": "make-report"}))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make the report")
    before = rpc.call("task.list", {"session_id": session})["tasks"]

    with pytest.raises(RpcError, match="recovery wait"):
        rpc.call("prompt.submit", {"session_id": session, "text": "Just try it again"})

    assert rpc.call("task.list", {"session_id": session})["tasks"] == before
    assert len(fake_openai.requests) == 1
