"""Chat Subagents deliver finished findings once while their siblings continue working."""

import json
import time

from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.harness.delegating_prompt import HANDED_OFF
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.api.woken_runs import tell
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import (
    FakeOpenAI,
    Hold,
    ToolCall,
    conversation,
    prompt_sent,
    task_note,
    task_state,
)
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _assign(job: str, call_id: str | None = None) -> ToolCall:
    return ToolCall(
        "Task",
        {"subagent_type": "executor", "description": "Subagent", "prompt": job},
        call_id=call_id,
    )


def _parent_requests(fake_openai: FakeOpenAI) -> list[Json]:
    return [body for body in fake_openai.requests if _parent(body)]


def test_a_reply_that_assigns_subagents_ends_normally_and_the_chat_reads_idle(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    child = Hold()
    fake_openai.reply(_assign("Find Acme's renewal date"), when=_parent)
    fake_openai.reply("I've set one subagent on Acme's renewal date.", when=_parent)
    fake_openai.reply(child, "Renewal: 1 March.", when=_child)
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "When does Acme renew?")

    assert events[-1]["payload"]["status"] == "complete"
    assert events[-1]["payload"]["text"] == "I've set one subagent on Acme's renewal date."
    assert rpc.call("session.resume", {"session_id": session})["running"] is False
    parent = next(t for t in rpc.call("task.list")["tasks"] if t["session_id"] == session)
    assert (parent["status"], parent["wait_reason"]) == ("waiting", "children")
    offered = {tool["name"] for tool in fake_openai.requests[0]["tools"]}
    assert "subagent_wait" not in offered

    fake_openai.reply(tell("Acme renews on 1 March."), when=_parent)
    child.release()
    delivered = rpc.events_until_complete(session_id=session)

    assert delivered[-1]["payload"]["status"] == "complete"
    assert delivered[-1]["payload"]["text"] == "Acme renews on 1 March."
    last = _parent_requests(fake_openai)[-1]
    assert "Renewal: 1 March." in task_note(last)
    [outcome] = task_state(last)["child_outcomes"]
    assert outcome["job"] == "Find Acme's renewal date"
    assert outcome["reported"] is True
    cue = task_note(_parent_requests(fake_openai)[-1])
    assert "finished subagent findings" in cue.lower()
    assert "Check the reports against their assignments and reuse their sources" in cue
    assert "Drafts meant to go out become cards through their own tools" in cue
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert not any("finished subagent findings" in m["text"].lower() for m in history)
    tasks = rpc.call("task.list")["tasks"]
    assert all(task["status"] == "completed" for task in tasks)


def test_a_helpers_result_reaches_the_user_after_atlas_said_a_helper_is_on_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The turn ended on its send; the helper finishing wakes Atlas again with no new message.
    child = Hold()
    fake_openai.reply(_assign("Find Acme's renewal date"), when=_parent)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "A helper is on it.", "end_turn": True}), when=_parent
    )
    fake_openai.reply(child, "Renewal: 1 March.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")

    fake_openai.reply("Acme renews on 1 March.", when=_parent)
    fake_openai.reply(
        tell("Acme renews on 1 March."),
        when=lambda body: _parent(body) and "Nobody saw that text" in json.dumps(body["input"]),
    )
    child.release()
    delivered = rpc.events_until_complete(session_id=session)

    assert delivered[-1]["payload"]["text"] == "Acme renews on 1 March."
    history = rpc.call("session.history", {"session_id": session})["messages"]
    shown = [part["content"] for m in history for part in m["parts"] if part["kind"] == "message"]
    assert shown == ["A helper is on it.", "Acme renews on 1 March."]


def test_a_helper_that_finished_before_atlas_heard_it_started_is_not_promised_a_wake_up(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # The renewal helper finishes while the turn's other call still runs (the notice helper, run
    # in the foreground), so the Task's result already carries its report and nothing will wake
    # Atlas for it: it is told the report, never that a helper is still on it.
    noticing = Hold()
    fake_openai.reply(
        _assign("Find Initech's renewal date", "renewal"),
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Subagent",
                "prompt": "Find Initech's notice period",
                "run_in_background": False,
            },
            call_id="notice",
        ),
        when=_parent,
    )
    fake_openai.reply(
        "Renewal: 1 April.",
        when=lambda b: "Your assignment: Find Initech's renewal" in prompt_sent(b),
    )
    fake_openai.reply(
        noticing,
        "Notice: 30 days.",
        when=lambda b: "Your assignment: Find Initech's notice" in prompt_sent(b),
    )
    fake_openai.reply("Initech renews on 1 April, with 30 days' notice.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Initech renew?"})
    noticing.wait_reached()
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        t["status"] == "completed" and "renewal" in t["instruction"]
        for t in rpc.call("task.list")["tasks"]
        if t["parent_id"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    noticing.release()
    rpc.events_until_complete(session_id=session)

    told = json.dumps(_parent_requests(fake_openai)[1]["input"])
    assert "Renewal: 1 April." in told
    assert HANDED_OFF not in told
    parent = next(t for t in rpc.call("task.list")["tasks"] if t["session_id"] == session)
    assert (parent["status"], parent["wait_reason"]) == ("completed", None)


def test_a_finished_chat_helper_is_delivered_once_while_its_sibling_keeps_working(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    faster, slower = Hold(), Hold()
    fake_openai.reply(
        _assign("Research Acme", "acme"), _assign("Research Globex", "globex"), when=_parent
    )
    fake_openai.reply("Two subagents are researching Acme and Globex.", when=_parent)
    fake_openai.reply(faster, "Acme sells widgets.", when=lambda b: _child(b) and "Acme" in str(b))
    fake_openai.reply(
        slower, "Globex sells gadgets.", when=lambda b: _child(b) and "Globex" in str(b)
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme and Globex")
    faster.wait_reached()
    slower.wait_reached()

    fake_openai.reply(tell("Acme sells widgets. Globex research is still running."), when=_parent)
    faster.release()
    deadline = time.monotonic() + HANG_GUARD
    while len(_parent_requests(fake_openai)) < 3:
        assert time.monotonic() < deadline, "Finished helper was withheld by its slow sibling"
        time.sleep(0.05)
    first = rpc.events_until_complete(session_id=session)

    assert first[-1]["payload"]["text"] == "Acme sells widgets. Globex research is still running."
    tasks = rpc.call("task.list")["tasks"]
    assert any(task["parent_id"] and task["status"] == "running" for task in tasks)
    time.sleep(1)
    assert len(_parent_requests(fake_openai)) == 3

    fake_openai.reply(tell("Globex sells gadgets; the comparison is complete."), when=_parent)
    slower.release()
    last = rpc.events_until_complete(session_id=session)

    assert last[-1]["payload"]["text"] == "Globex sells gadgets; the comparison is complete."
    time.sleep(1)
    assert len(_parent_requests(fake_openai)) == 4


def test_a_delivered_batch_is_not_delivered_again_after_a_restart(
    fake_openai: FakeOpenAI, client: TestClient, clock: MovableClock
) -> None:
    with client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        fake_openai.reply(_assign("Find Acme's renewal date"), when=_parent)
        fake_openai.reply("One subagent is on it.", when=_parent)
        answered = Hold()
        fake_openai.reply(answered, "Renewal: 1 March.", when=_child)
        fake_openai.reply(tell("Acme renews on 1 March."), when=_parent)
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "When does Acme renew?")
        answered.release()
        rpc.events_until_complete(session_id=session)
    requests = len(fake_openai.requests)

    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as restarted,
        restarted.websocket_connect("/ws") as socket,
    ):
        time.sleep(1.5)
        rpc = Rpc(socket)
        tasks = rpc.call("task.list")["tasks"]

    assert len(fake_openai.requests) == requests
    assert all(task["status"] == "completed" for task in tasks)


def test_results_atlas_already_read_are_not_delivered_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    checking = Hold()
    fake_openai.reply(_assign("Find Acme's renewal date"), when=_parent)
    fake_openai.reply(checking, ToolCall("CheckSubagent"), when=_parent)
    fake_openai.reply("Acme renews on 1 March.", when=_parent)
    fake_openai.reply("Renewal: 1 March.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    checking.wait_reached()
    deadline = time.monotonic() + HANG_GUARD
    while not all(
        t["status"] == "completed" for t in rpc.call("task.list")["tasks"] if t["parent_id"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    checking.release()

    answered = rpc.events_until_complete(session_id=session)

    assert answered[-1]["payload"]["text"] == "Acme renews on 1 March."
    time.sleep(1.5)
    assert len(_parent_requests(fake_openai)) == 3
    assert all(task["status"] == "completed" for task in rpc.call("task.list")["tasks"])


def test_a_message_sent_during_a_batch_report_still_gets_the_results_told(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    reporting = Hold()
    fake_openai.reply(_assign("Write a poem about Acme"), when=_parent)
    fake_openai.reply("A subagent is writing the poem.", when=_parent)
    answered = Hold()
    fake_openai.reply(answered, "Acme, maker of anvils.", when=_child)
    fake_openai.reply("Here is the poem: ", reporting, "Acme, maker of anvils.", when=_parent)
    fake_openai.reply("12 × 12 = 144. And the poem: Acme, maker of anvils.", when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Have a subagent write a poem about Acme")
    answered.release()
    reporting.wait_reached()

    answer = correct_while_held(rpc, session, "Meanwhile, what is 12 times 12?", reporting, handed)
    rpc.events_until_complete(session_id=session)

    # The report's call finished first; the run then read the question before its next call.
    assert answer["status"] == "steered"

    assert "finished subagent findings" in task_note(_parent_requests(fake_openai)[-1]).lower()
    last = conversation(_parent_requests(fake_openai)[-1])
    assert any("12 times 12" in str(item.get("content")) for item in last)
