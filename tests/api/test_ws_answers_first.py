"""A request's answer reaches the client before any event it caused: a window that sent a message
knows its run started before the run's first words, and one that renamed a chat has its answer
before the new title reaches every window."""

from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI


def test_a_message_s_answer_comes_before_any_event_of_the_run_it_started(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.")
    session = rpc.call("session.create")["session_id"]

    asked = rpc.send("prompt.submit", {"session_id": session, "text": "When does Acme renew?"})
    before = [e for e in rpc.events_before_answer(asked) if e.get("session_id") == session]
    rpc.events_until_complete(session_id=session)

    assert before == []


def test_a_renamed_chat_s_answer_comes_before_its_new_title(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme renews in March.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "When does Acme renew?")
    rpc.received()

    asked = rpc.send("session.rename", {"session_id": session, "title": "Acme renewal"})

    assert "session.title" not in rpc.before_answer(asked)
    assert any(
        event["type"] == "session.title" and event["payload"]["title"] == "Acme renewal"
        for event in rpc.received()
    )
