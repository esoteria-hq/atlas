"""A chat message, or an answer to Atlas's question, sent while Forget everything runs waits with
the chat told so, then runs once it ends with its own message: the files and pictures sent with
it, and the message id its client was given
(docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""

import base64
from typing import Any

import pytest

from atlas.store import forget_hold
from tests.api.message_uploads import PIXEL, upload
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_chat_question_answers import waiting
from tests.fakes.fake_openai import FakeOpenAI, conversation

type Json = dict[str, Any]

SAYS = "Atlas will start on this once Forget everything has finished."
SEEN = "data:image/png;base64," + base64.b64encode(PIXEL).decode()


def _pictures(request: Json) -> list[str]:
    """Every picture a model request sends, as its data URL."""
    return [
        part["image_url"]
        for item in conversation(request)
        if isinstance(item.get("content"), list)
        for part in item["content"]
        if part.get("type") == "input_image"
    ]


def _held_then_run(rpc: Rpc, fake_openai: FakeOpenAI, session: str, send: Json) -> Json:
    """`send` (a method and its params) while Forget everything runs: the chat is told the work
    waits and nothing reaches the model; its answer once Forget everything lets go, then run."""
    asked = len(fake_openai.requests)
    with forget_hold.holding():
        answer = rpc.call(send["method"], send["params"])
        held = rpc.events_until_complete(session_id=session)
        assert held[-1]["payload"]["text"] == SAYS
        assert len(fake_openai.requests) == asked
        # Nothing runs, so a window opening the chat shows no run going, and the job says why.
        resumed = rpc.call("session.resume", {"session_id": session})
        assert (resumed["running"], resumed["inflight"]) == (False, None)
        assert _held_lines(rpc, session) == [SAYS]
    rpc.events_until_complete(session_id=session)
    assert _held_lines(rpc, session) == [None]
    return answer


def _held_lines(rpc: Rpc, session: str) -> list[str | None]:
    """What the chat's job says it waits on, as a window reads it."""
    listed = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
    return [task["held_line"] for task in listed if task["parent_id"] is None]


def _message(rpc: Rpc, session: str, text: str) -> Json:
    (message,) = [
        m
        for m in rpc.call("session.history", {"session_id": session})["messages"]
        if m["text"] == text
    ]
    return message


def test_a_chat_with_a_picture_sent_while_forget_everything_runs_runs_with_it_after(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    shot = upload(rpc, session, "shot.png", PIXEL, "image/png")
    fake_openai.reply("A pixel.")

    accepted = _held_then_run(
        rpc,
        fake_openai,
        session,
        {
            "method": "prompt.submit",
            "params": {"session_id": session, "text": "What is this?", "file_ids": [shot]},
        },
    )

    (request,) = fake_openai.requests
    assert _pictures(request) == [SEEN]
    sent = _message(rpc, session, "What is this?")
    assert (accepted["message_id"], [f["id"] for f in sent["files"]]) == (sent["id"], [shot])


@pytest.mark.parametrize("by", ["task.answer", "prompt.submit"])
def test_an_answer_with_a_picture_sent_while_forget_everything_runs_keeps_its_own_message(
    fake_openai: FakeOpenAI, rpc: Rpc, by: str
) -> None:
    session, task, question = waiting(rpc, fake_openai)
    shot = upload(rpc, session, "contract.png", PIXEL, "image/png")
    fake_openai.reply("Reviewed the supplied contract.")
    params: Json = {"text": "Review this version.", "file_ids": [shot]}
    params |= (
        {"task_id": task, "question_id": question}
        if by == "task.answer"
        else {"session_id": session}
    )

    answered = _held_then_run(rpc, fake_openai, session, {"method": by, "params": params})

    assert _pictures(fake_openai.requests[-1]) == [SEEN]
    answer = _message(rpc, session, "Review this version.")
    assert [f["id"] for f in answer["files"]] == [shot]
    assert _message(rpc, session, "Review the contract")["files"] == []
    if by == "prompt.submit":
        assert answered["message_id"] == answer["id"]


@pytest.mark.parametrize("again", ["Ask it again", "a second message"])
def test_a_held_message_asked_again_or_followed_runs_once_after(
    fake_openai: FakeOpenAI, rpc: Rpc, again: str
) -> None:
    """A message held by Forget everything, then asked again (its reply's Ask it again) or
    followed by another before it ends, makes one run once it has finished, never one more for
    the message replaced or answered with the next."""
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("The order ships Friday.")
    then: Json = (
        {"text": "When does the order ship?"}
        if again == "Ask it again"
        else {"text": "And to which address?"}
    )

    with forget_hold.holding():
        first = rpc.call("prompt.submit", {"session_id": session, "text": "When does it ship?"})
        rpc.events_until_complete(session_id=session)
        if again == "Ask it again":
            then |= {"truncate_before_message_id": first["message_id"], "confirm_truncate": True}
        rpc.call("prompt.submit", {"session_id": session, **then})
        assert rpc.events_until_complete(session_id=session)[-1]["payload"]["text"] == SAYS
    wait_calls(rpc, fake_openai, 1)

    assert len(fake_openai.requests) == 1
    assert then["text"] in str(fake_openai.requests[0]["input"])
    statuses = [t["status"] for t in rpc.call("task.list", {"session_id": session})["tasks"]]
    assert sorted(statuses) == ["completed", "stopped"]
