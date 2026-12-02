"""Two authenticated creators converge on one durable reminder while their runs overlap."""

from fastapi.testclient import TestClient

from tests.api.routine_tool_calls import READ_THE_SKILL, creates
from tests.api.rpc import Rpc
from tests.api.test_automatic_routines import follow_up, settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall


def test_overlapping_creators_reuse_one_routine_without_losing_an_origin(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
    client: TestClient,
) -> None:
    hold = Hold()
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(hold, ToolCall("UpdateRoutine", {"action": "create", **follow_up(clock)}))
    first_session = rpc.call("session.create")["session_id"]
    rpc.call(
        "prompt.submit",
        {"session_id": first_session, "text": "Remind me about invoice 123 tomorrow UTC."},
    )
    hold.wait_reached()
    try:
        with client.websocket_connect("/ws") as socket:
            second = Rpc(socket)
            creates(fake_openai, follow_up(clock))
            fake_openai.reply("The reminder is saved.")
            session = second.call("session.create")["session_id"]
            second.submit(session, "Remind me about invoice 123 tomorrow UTC.")
        fake_openai.reply("The existing reminder was reused.")
    finally:
        hold.release()
    task = rpc.call("task.list", {"session_id": first_session})["tasks"][0]
    assert settled(rpc, task["id"])["status"] == "completed"
    saved = rpc.call("routine.list")["routines"]
    assert len(saved) == 1
    assert len(saved[0]["automation"]["origins"]) == 2
