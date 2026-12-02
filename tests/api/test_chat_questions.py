"""Questions follow Grok Bot: in a chat a SendToUser widget of one-line options, one at a time,
ending Atlas's turn; the answer comes back as the user's message with a note naming the question;
Dismiss in a chat lets Atlas carry on without an answer, told once on its next turn
(`.scratch/chat-cards/issues/08-questions-follow-grok-bot.md`)."""

import json
from typing import Any

from tests.api.rpc import Rpc
from tests.api.widgets import widget_arguments
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

CHOICE = widget_arguments(
    "What should I do with the Northwind deal?",
    ["Send Priya a check-in", "Move it to Nurture", "Mark it Closed Lost"],
    danger="Mark it Closed Lost",
)


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for request in fake_openai.requests
            for item in conversation(request)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def _asked(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, str, str]:
    """A chat turn that asks CHOICE; its session, task and question."""
    fake_openai.reply(ToolCall("SendToUser", CHOICE, call_id="ask-1"))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "What's going on with Northwind?")
    task = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]["id"]
    question = rpc.call("task.questions", {"task_id": task})["question_id"]
    return session, task, question


def test_a_question_without_options_is_refused(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    no_options = widget_arguments("What's the budget?", [])
    fake_openai.reply(ToolCall("SendToUser", no_options, call_id="ask-1"))
    fake_openai.reply("I'll go with last quarter's budget.")
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Plan the Q1 campaign")

    assert "1 to 6 options" in _output(fake_openai, "ask-1")["error"]


def test_a_question_ends_the_turn_and_a_second_in_it_is_refused(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall("SendToUser", CHOICE, call_id="ask-1"),
        ToolCall("SendToUser", CHOICE, call_id="ask-2"),
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "What's going on with Northwind?")

    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "answer")
    # The next call reads what each call answered: the second was never shown.
    question = rpc.call("task.questions", {"task_id": task["id"]})["question_id"]
    fake_openai.reply("Here's a check-in to Priya.")
    rpc.call("task.answer", {"task_id": task["id"], "question_id": question, "text": "Check in"})
    rpc.events_until_complete(session_id=session)
    assert "only one can be open at a time" in _output(fake_openai, "ask-2")["error"]


def test_the_answer_comes_back_as_the_users_message_naming_the_question(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, task, question = _asked(fake_openai, rpc)
    fake_openai.reply("Here's a two-line check-in to Priya.")

    rpc.call(
        "task.answer",
        {"task_id": task, "question_id": question, "text": "Send Priya a check-in"},
    )
    rpc.events_until_complete(session_id=session)

    told = json.dumps(conversation(fake_openai.requests[-1]))
    assert (
        f'[Answering your question {question}: \\"What should I do with the Northwind deal?' in told
    )
    assert '\\"]\\nSend Priya a check-in' in told


def test_a_reply_typed_instead_is_read_as_maybe_the_answer(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, _, _ = _asked(fake_openai, rpc)
    fake_openai.reply("Leaving Northwind. Brightline's renewal is in 3 weeks.")

    rpc.submit(session, "Leave Northwind for now, what about Brightline?")

    told = json.dumps(conversation(fake_openai.requests[-1]))
    assert "they replied in chat instead of answering on the card" in told


def test_dismissing_a_chat_question_lets_atlas_carry_on_told_once_on_its_next_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, task, question = _asked(fake_openai, rpc)

    rpc.call("task.dismiss_question", {"task_id": task, "question_id": question})

    [after] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert after["status"] == "completed"
    fake_openai.reply("Brightline's renewal is in 3 weeks.")
    rpc.submit(session, "What about Brightline?")
    told = json.dumps(fake_openai.requests[-1]["input"])
    assert "The user dismissed your question" in told
    assert "Don't ask it again or wait for an answer" in told
