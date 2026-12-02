"""A question in a chat is a SendToUser widget: one question with its options, the last thing Atlas
sends, and it ends the turn. The user's pick (read as the option's value) or their own words come
as their next message; a dismissed widget is a decline, and one that goes when the user moves on
is dismissed by their next message (docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md).
"""

import json
from typing import Any

from tests.api.rpc import Json, Rpc
from tests.api.slow_steps import slow_step
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation, prompt_sent

WHO_FIRST: dict[str, Any] = {
    "prompt": "Who should I reach first?",
    "options": [
        {"label": "Founders", "value": "Start with the founders", "style": "primary"},
        {"label": "Sales leaders"},
        {"label": "Delete the list", "style": "danger"},
    ],
}


def widget(**more: Any) -> ToolCall:
    return ToolCall("SendToUser", {"type": "widget", "widget": {**WHO_FIRST, **more}})


def send(content: str, **more: Any) -> ToolCall:
    return ToolCall("SendToUser", {"content": content, **more})


def asked(rpc: Rpc, fake: FakeOpenAI, **more: Any) -> tuple[str, str, list[Json]]:
    """A chat whose turn ended on the widget: its session, its task and the turn's events."""
    fake.reply(send("I found the product story, but no target segment."), widget(**more))
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Run outreach for me")
    task = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]["id"]
    return session, task, events


def last_user_words(fake: FakeOpenAI) -> str:
    [*_, said] = [
        item
        for item in conversation(fake.requests[-1])
        if item.get("role") == "user" and isinstance(item.get("content"), str)
    ]
    return said["content"]


def test_a_widget_shows_as_a_question_card_and_ends_the_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _, task, events = asked(rpc, fake_openai, allowCustom=True)

    [question] = [event["payload"] for event in events if event["type"] == "questions.asked"]
    assert question["questions"] == [
        {
            "question": "Who should I reach first?",
            "options": ["Founders", "Sales leaders", "Delete the list"],
            "option_details": {
                "Founders": {"description": None, "style": "primary"},
                "Sales leaders": {"description": None, "style": "default"},
                "Delete the list": {"description": None, "style": "danger"},
            },
            "answer_kind": "choice",
            "multi_select": False,
            "danger": "Delete the list",
            "help_text": None,
            "allow_custom": True,
            "dismiss_on_move_on": False,
            "presentation": "widget",
        }
    ]
    # The words before it are a message; the widget is no bubble of its own.
    assert [e["payload"]["content"] for e in events if e["type"] == "message.sent"] == [
        "I found the product story, but no target segment."
    ]
    # It ended the turn: one model call, and the task waits on the user's answer.
    assert len(fake_openai.requests) == 1
    [view] = rpc.call("task.list", {"task_id": task})["tasks"]
    assert (view["status"], view["wait_reason"]) == ("waiting", "answer")
    card = rpc.call("task.questions", {"task_id": task})
    assert card["questions"][0]["options"] == ["Founders", "Sales leaders", "Delete the list"]
    assert card["questions"][0]["presentation"] == "widget"


def test_a_pick_comes_back_as_the_users_message_read_as_its_value(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, task, _ = asked(rpc, fake_openai)
    question = rpc.call("task.questions", {"task_id": task})["question_id"]
    fake_openai.reply(send("Starting with the founders.", end_turn=True))

    assert rpc.call("task.answer", {"task_id": task, "question_id": question, "text": "Founders"})[
        "accepted"
    ]
    rpc.events_until_complete(session_id=session)

    assert last_user_words(fake_openai).splitlines()[1] == "Start with the founders"
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert [m["text"] for m in history if m["role"] == "rep"][-1] == "Founders"


def test_an_answer_sent_while_the_steps_beside_the_question_run_leaves_nothing_waiting(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    step, reviewing = slow_step(fake_openai)
    fake_openai.reply(widget(), step)
    fake_openai.reply(send("Starting with the founders.", end_turn=True))
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Run outreach for me"})
    reviewing.wait_reached()

    asked = rpc.send("prompt.submit", {"session_id": session, "text": "The founders"})
    reviewing.release()
    assert rpc.answer(asked)["status"] == "steered"
    rpc.events_until_complete(session_id=session)

    [task] = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("completed", None)


def test_typed_words_answer_it_as_written(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session, task, _ = asked(rpc, fake_openai, allowCustom=True)
    question = rpc.call("task.questions", {"task_id": task})["question_id"]
    fake_openai.reply(send("Starting with the CFOs.", end_turn=True))

    rpc.call("task.answer", {"task_id": task, "question_id": question, "text": "CFOs first"})
    rpc.events_until_complete(session_id=session)

    assert "CFOs first" in last_user_words(fake_openai)


def test_a_dismissed_widget_is_a_decline_atlas_reads_next_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, task, _ = asked(rpc, fake_openai)
    question = rpc.call("task.questions", {"task_id": task})["question_id"]

    assert rpc.call("task.dismiss_question", {"task_id": task, "question_id": question})["accepted"]
    fake_openai.reply(send("Drafting for both.", end_turn=True))
    rpc.submit(session, "Go ahead")

    assert "The user dismissed your question" in json.dumps(fake_openai.requests[-1]["input"])


def test_moving_on_dismisses_a_widget_that_goes_when_the_user_moves_on(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, _, _ = asked(rpc, fake_openai, dismissOnMoveOn=True)
    fake_openai.reply(send("Here's the Acme renewal date.", end_turn=True))

    rpc.submit(session, "Actually, when does Acme renew?")

    said = last_user_words(fake_openai)
    assert "dismissed your question" in said and "may be the answer" not in said


def test_without_it_moving_on_may_or_may_not_answer_the_widget(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, _, _ = asked(rpc, fake_openai)
    fake_openai.reply(send("Starting with the CFOs.", end_turn=True))

    rpc.submit(session, "The CFOs")

    assert "may be the answer" in last_user_words(fake_openai)


def test_an_old_ask_user_call_asks_through_the_widget(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    old = {"questions": [{"question": "Which year?", "options": ["2026", "2027"]}]}
    fake_openai.reply(ToolCall("ask_user", old))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Analyze the renewal")

    [question] = [e["payload"] for e in events if e["type"] == "questions.asked"]
    assert [q["options"] for q in question["questions"]] == [["2026", "2027"]]
    assert len(fake_openai.requests) == 1


def test_an_old_call_asking_several_questions_is_refused_saying_what_to_send(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    several = {
        "questions": [
            {"question": "Which year?", "options": ["2026", "2027"]},
            {"question": "Which region?", "options": ["EMEA", "US"]},
        ]
    }
    fake_openai.reply(ToolCall("ask_user", several, call_id="old"))
    fake_openai.reply(send("Which year should I use?", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Analyze the renewal")

    [result] = [item for item in conversation(fake_openai.requests[1]) if "output" in item]
    assert "its own SendToUser widget" in result["output"]


def test_the_chat_offers_the_widget_and_no_other_question_tool(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(send("Hi.", end_turn=True))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Hi")

    [request] = fake_openai.requests
    names = {tool["name"] for tool in request["tools"]}
    assert "AskUserQuestion" not in names and "ask_user" not in names
    [tool] = [tool for tool in request["tools"] if tool["name"] == "SendToUser"]
    assert tool["parameters"]["properties"]["type"]["enum"] == ["text", "attachment", "widget"]
    assert "## Asking for decisions" in prompt_sent(request)
    assert "blocking=false" not in prompt_sent(request)


def test_widget_keeps_each_options_explanation_and_style(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    options = [
        {"label": "Founders", "description": "They own the budget.", "style": "primary"},
        {"label": "Delete the list", "description": "Remove every contact.", "style": "danger"},
        {"label": "Delete inactive contacts", "style": "danger"},
    ]
    _, task, events = asked(rpc, fake_openai, options=options)
    expected = {
        "Founders": {"description": "They own the budget.", "style": "primary"},
        "Delete the list": {"description": "Remove every contact.", "style": "danger"},
        "Delete inactive contacts": {"description": None, "style": "danger"},
    }
    [event] = [event["payload"] for event in events if event["type"] == "questions.asked"]
    assert event["questions"][0]["option_details"] == expected
    assert (
        rpc.call("task.questions", {"task_id": task})["questions"][0]["option_details"] == expected
    )
