"""The user keeps chatting while Subagents work: a message leaves them working, Atlas stops only
the ones it makes irrelevant, and each finished Subagent batch still arrives once."""

import time
from collections.abc import Callable

from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.rpc import Json, Rpc
from tests.api.woken_runs import tell
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _about(name: str) -> Callable[[Json], bool]:
    return lambda body: _child(body) and name in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _assign(job: str, call_id: str | None = None) -> ToolCall:
    return ToolCall(
        "Task",
        {"subagent_type": "executor", "description": "Subagent", "prompt": job},
        call_id=call_id,
    )


def _children(rpc: Rpc) -> list[Json]:
    return [task for task in rpc.call("task.list")["tasks"] if task["parent_id"]]


def _until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_a_message_while_subagents_work_is_answered_and_leaves_them_working(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    research = Hold()
    fake_openai.reply(_assign("Research Acme"), when=_parent)
    fake_openai.reply("A subagent is researching Acme.", when=_parent)
    fake_openai.reply(research, "Acme sells widgets.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    research.wait_reached()

    fake_openai.reply("Your next meeting is at 3pm.", when=_parent)
    answered = rpc.submit(session, "When is my next meeting?")

    assert answered[-1]["payload"]["text"] == "Your next meeting is at 3pm."
    [child] = _children(rpc)
    assert child["status"] == "running" and not child["superseded"]
    fake_openai.reply(tell("Acme sells widgets, the subagent found."), when=_parent)
    research.release()
    delivered = rpc.events_until_complete(session_id=session)
    assert delivered[-1]["payload"]["text"] == "Acme sells widgets, the subagent found."
    assert all(task["status"] == "completed" for task in rpc.call("task.list")["tasks"])


def test_a_correction_during_a_run_leaves_subagents_working(
    fake_openai: FakeOpenAI, rpc: Rpc, handed: Handed
) -> None:
    research, reply = Hold(), Hold()
    fake_openai.reply(_assign("Research Acme"), when=_parent)
    fake_openai.reply("Researching ", reply, "Acme.", when=_parent)
    fake_openai.reply("Researching Acme, and noted Globex for later.", when=_parent)
    fake_openai.reply(research, "Acme sells widgets.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Research Acme"})
    reply.wait_reached()

    answer = correct_while_held(rpc, session, "Also keep Globex in mind", reply, handed)
    rpc.events_until_complete(session_id=session)
    research.wait_reached()

    assert answer["status"] == "redirected"

    [child] = _children(rpc)
    assert child["status"] == "running" and not child["superseded"]
    fake_openai.reply(tell("Acme sells widgets."), when=_parent)
    research.release()
    rpc.events_until_complete(session_id=session)


def test_atlas_stops_only_the_subagent_a_message_makes_irrelevant(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    acme, globex = Hold(), Hold()
    fake_openai.reply(_assign("Research Acme", "a"), _assign("Research Globex", "g"), when=_parent)
    fake_openai.reply("Two subagents are researching.", when=_parent)
    fake_openai.reply(acme, "Acme sells widgets.", when=_about("Acme"))
    fake_openai.reply(globex, "Globex sells gadgets.", when=_about("Globex"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme and Globex")
    acme.wait_reached()
    globex.wait_reached()
    globex_task = next(t for t in _children(rpc) if t["instruction"] == "Research Globex")

    fake_openai.reply(ToolCall("StopSubagent", {"subagent_id": globex_task["id"]}), when=_parent)
    fake_openai.reply("Dropped Globex; Acme is still being researched.", when=_parent)
    rpc.submit(session, "Forget Globex")

    statuses = {t["instruction"]: t["status"] for t in _children(rpc)}
    assert statuses == {"Research Acme": "running", "Research Globex": "stopped"}
    fake_openai.reply(tell("Acme sells widgets."), when=_parent)
    acme.release()
    globex.release()
    rpc.events_until_complete(session_id=session)


def test_a_batch_that_finishes_during_a_reply_arrives_after_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    reply = Hold()
    fake_openai.reply(_assign("Research Acme"), when=_parent)
    fake_openai.reply("A subagent is researching Acme.", when=_parent)
    research = Hold()
    fake_openai.reply(research, "Acme sells widgets.", when=_child)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    research.wait_reached()
    fake_openai.reply("Your next meeting ", reply, "is at 3pm.", when=_parent)
    rpc.call("prompt.submit", {"session_id": session, "text": "When is my next meeting?"})
    reply.wait_reached()
    research.release()
    _until(lambda: _children(rpc)[0]["status"] == "completed")

    fake_openai.reply(tell("Acme sells widgets."), when=_parent)
    reply.release()
    answered = rpc.events_until_complete(session_id=session)
    delivered = rpc.events_until_complete(session_id=session)

    assert answered[-1]["payload"]["text"] == "Your next meeting is at 3pm."
    assert delivered[-1]["payload"]["text"] == "Acme sells widgets."


def test_a_finished_batch_is_not_held_back_by_a_later_one(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    acme, globex = Hold(), Hold()
    fake_openai.reply(_assign("Research Acme"), when=_parent)
    fake_openai.reply("A subagent is researching Acme.", when=_parent)
    fake_openai.reply(acme, "Acme sells widgets.", when=_about("Acme"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Research Acme")
    acme.wait_reached()
    fake_openai.reply(_assign("Research Globex"), when=_parent)
    fake_openai.reply("Another subagent is researching Globex.", when=_parent)
    fake_openai.reply(globex, "Globex sells gadgets.", when=_about("Globex"))
    rpc.submit(session, "Research Globex too")
    globex.wait_reached()

    fake_openai.reply(tell("Acme sells widgets."), when=_parent)
    acme.release()
    delivered = rpc.events_until_complete(session_id=session)

    assert delivered[-1]["payload"]["text"] == "Acme sells widgets."
    globex_task = next(t for t in _children(rpc) if t["instruction"] == "Research Globex")
    assert globex_task["status"] == "running"
    fake_openai.reply(tell("Globex sells gadgets."), when=_parent)
    globex.release()
    assert rpc.events_until_complete(session_id=session)[-1]["payload"]["text"] == (
        "Globex sells gadgets."
    )
