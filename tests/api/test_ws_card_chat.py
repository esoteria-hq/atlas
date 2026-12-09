"""Asking Atlas about a result card starts a normal chat with the card attached."""

import pytest

from tests.api.rpc import Rpc, RpcError
from tests.api.test_routine_cards import wait_for_card
from tests.fakes.fake_openai import FakeOpenAI, conversation


def _finish_routine_card(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    fake_openai.reply("Anthropic confirmed that paid features are paused.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Billing watch",
            "instruction": "Check billing alerts",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for_card(rpc, task_id, "completed")
    return task_id


def test_prompt_submit_with_execution_id_attaches_card_and_links_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    task_id = _finish_routine_card(fake_openai, rpc)
    session_id = rpc.call("session.create", {})["session_id"]
    fake_openai.reply("I checked the renewal alert and can help update billing.")

    submitted = rpc.call(
        "prompt.submit",
        {
            "session_id": session_id,
            "text": "What should I do next?",
            "execution_id": task_id,
        },
    )
    rpc.events_until_complete(session_id=session_id)

    [*_, sent_to_model] = [
        str(item["content"])
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "message" and item.get("role") == "user"
    ]
    assert sent_to_model.startswith("What should I do next?\n\n")
    assert "Anthropic confirmed that paid features are paused." in sent_to_model

    listed = rpc.call("session.list")["sessions"]
    assert [s["id"] for s in listed] == [session_id]

    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    rep_msg = next(m for m in history if m["id"] == submitted["message_id"])
    assert rep_msg["text"] == "What should I do next?"
    assert rep_msg["card"] == {
        "execution_id": task_id,
        "title": "Billing watch",
        "about": {"routine": "Billing watch", "item": None},
        "summary": "Anthropic confirmed that paid features are paused.",
        "your_move": "",
    }

    card = rpc.call("execution.get", {"task_id": task_id})["card"]
    assert card["chat_session_id"] == session_id
    assert card["discussion"] == []

    fake_openai.reply("Sure, let's check the invoice.")
    follow = rpc.call("prompt.submit", {"session_id": session_id, "text": "Check the invoice too."})
    rpc.events_until_complete(session_id=session_id)
    history_after = rpc.call("session.history", {"session_id": session_id})["messages"]
    follow_msg = next(m for m in history_after if m["id"] == follow["message_id"])
    assert follow_msg["card"] is None


def test_prompt_submit_refuses_unknown_execution_id(rpc: Rpc) -> None:
    session_id = rpc.call("session.create", {})["session_id"]
    with pytest.raises(RpcError) as exc:
        rpc.call(
            "prompt.submit",
            {"session_id": session_id, "text": "Why?", "execution_id": "missing-card"},
        )
    assert exc.value.code == -32602


def test_deleting_linked_chat_clears_card_chat_session_id(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    task_id = _finish_routine_card(fake_openai, rpc)
    session_id = rpc.call("session.create", {})["session_id"]
    fake_openai.reply("Got it.")
    rpc.call(
        "prompt.submit",
        {"session_id": session_id, "text": "Summarize this", "execution_id": task_id},
    )
    rpc.events_until_complete(session_id=session_id)
    assert rpc.call("execution.get", {"task_id": task_id})["card"]["chat_session_id"] == session_id

    rpc.call("session.delete", {"session_id": session_id})
    card = rpc.call("execution.get", {"task_id": task_id})["card"]
    assert card["chat_session_id"] is None
