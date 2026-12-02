"""Old card callbacks affect only their original task and question."""

import pytest

from tests.api.rpc import Rpc, RpcError
from tests.api.widgets import ask as widget
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def ask(fake: FakeOpenAI, question: str, call_id: str) -> None:
    fake.reply(widget(question, ["Yes", "No"], call_id=call_id))


def current(rpc: Rpc, session: str):
    return rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]


def test_a_new_question_does_not_inherit_an_older_question_snooze(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = rpc.call("session.create")["session_id"]
    ask(fake_openai, "Which market?", "market")
    rpc.submit(session, "Prepare a market plan")
    task = current(rpc, session)
    rpc.call(
        "execution.attention", {"task_id": task["id"], "action": "not_now", "question_id": "market"}
    )
    ask(fake_openai, "Which channel?", "channel")
    rpc.submit(session, "Use the UK market")
    asked = rpc.call("task.questions", {"task_id": task["id"]})
    assert asked["question_id"] == "channel"
    assert asked["set_aside_until"] is None


def test_an_old_connect_card_does_not_answer_a_new_unrelated_question(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(
        "Connect to read Acme.",
        ToolCall(
            "AskToConnect",
            {"connector": "hubspot", "why": "to read Acme"},
            call_id="connect-acme",
        ),
    )
    rpc.submit(session, "Read the Acme deal")
    [old] = rpc.call("connect_card.list", {"session_id": session})["cards"]
    ask(fake_openai, "Which city?", "city")
    rpc.submit(session, "Ignore the deal. Plan a trip instead.")
    before = current(rpc, session)
    assert rpc.call("task.questions", {"task_id": before["id"]})["question_id"] == "city"
    calls = len(fake_openai.requests)
    fake_openai.reply("This must not reach the trip task.")
    rpc.call("connect_card.not_now", {"card_id": old["id"]})
    after = current(rpc, session)
    assert (after["status"], after["wait_reason"]) == ("waiting", "answer")
    assert len(fake_openai.requests) == calls


def test_an_old_question_dismiss_cannot_stop_the_next_question(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = rpc.call("session.create")["session_id"]
    ask(fake_openai, "Which market?", "market")
    rpc.submit(session, "Prepare a market plan")
    task = current(rpc, session)
    ask(fake_openai, "Which channel?", "channel")
    rpc.submit(session, "Use the UK market")
    with pytest.raises(RpcError, match="question changed"):
        rpc.call(
            "execution.attention",
            {"task_id": task["id"], "action": "dismiss", "question_id": "market"},
        )
    assert current(rpc, session)["status"] == "waiting"
    assert rpc.call("task.questions", {"task_id": task["id"]})["question_id"] == "channel"


def test_an_answer_without_question_identity_cannot_settle_the_next_question(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session = rpc.call("session.create")["session_id"]
    ask(fake_openai, "Which market?", "market")
    rpc.submit(session, "Prepare a market plan")
    task = current(rpc, session)
    ask(fake_openai, "Which channel?", "channel")
    rpc.submit(session, "Use the UK market")
    calls = len(fake_openai.requests)
    fake_openai.reply("The plan is ready.")
    assert rpc.call("task.answer", {"task_id": task["id"], "text": "LinkedIn"}) == {
        "accepted": False
    }
    assert rpc.call("task.questions", {"task_id": task["id"]})["question_id"] == "channel"
    assert len(fake_openai.requests) == calls
    assert rpc.call(
        "task.answer", {"task_id": task["id"], "question_id": "channel", "text": "LinkedIn"}
    ) == {"accepted": True}
