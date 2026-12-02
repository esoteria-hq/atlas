"""Held chat question replies keep the exact question fence and ordinary attachment semantics."""

import json
from contextlib import closing

import pytest

from atlas.store.db import connect
from tests.api.message_uploads import PIXEL, upload
from tests.api.rpc import Rpc, RpcError
from tests.api.widgets import ask
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation


def waiting(rpc: Rpc, fake: FakeOpenAI) -> tuple[str, str, str]:
    session = rpc.call("session.create")["session_id"]
    fake.reply(ask("Which contract?", ["The 2025 one", "The new one"]))
    rpc.submit(session, "Review the contract")
    task = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"][0]["id"]
    question = rpc.call("task.questions", {"task_id": task})["question_id"]
    return session, task, question


@pytest.mark.parametrize("picture", [False, True])
def test_fenced_chat_answer_keeps_its_message_files_and_picture_input(
    rpc: Rpc, fake_openai: FakeOpenAI, picture: bool
) -> None:
    session, task, question = waiting(rpc, fake_openai)
    name, media, content = (
        ("contract.png", "image/png", PIXEL)
        if picture
        else ("contract.txt", "text/plain", b"Renews yearly.")
    )
    file = upload(rpc, session, name, content, media)
    fake_openai.reply("Reviewed the supplied contract.")
    assert rpc.call(
        "task.answer",
        {
            "task_id": task,
            "question_id": question,
            "text": "Review this version.",
            "file_ids": [file],
        },
    )["accepted"]
    rpc.events_until_complete(session_id=session)
    history = rpc.call("session.history", {"session_id": session})["messages"]
    answers = [m for m in history if m["text"] == "Review this version."]
    assert len(answers) == 1
    assert answers[0]["files"] == [
        {"id": file, "name": name, "media_type": media, "size": len(content)}
    ]
    sent = conversation(fake_openai.requests[-1])
    assert file in json.dumps(sent) and name in json.dumps(sent)
    images = [
        part
        for item in sent
        if isinstance(item.get("content"), list)
        for part in item["content"]
        if part.get("type") == "input_image"
    ]
    assert len(images) == int(picture)
    assert not rpc.call(
        "task.answer",
        {
            "task_id": task,
            "question_id": question,
            "text": "Review this version.",
            "file_ids": [file],
        },
    )["accepted"]


def test_fenced_chat_answer_rejects_stale_question_and_other_chat_files(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, task, question = waiting(rpc, fake_openai)
    other = rpc.call("session.create")["session_id"]
    file = upload(rpc, other, "private.txt", b"Other session.", "text/plain")
    before = rpc.call("session.history", {"session_id": session})
    params = {"task_id": task, "question_id": question, "text": "Read this.", "file_ids": [file]}
    assert not rpc.call("task.answer", {**params, "question_id": "stale"})["accepted"]
    with pytest.raises(RpcError, match="isn't in this chat"):
        rpc.call("task.answer", params)
    assert rpc.call("session.history", {"session_id": session}) == before
    assert len(fake_openai.requests) == 1


def test_fenced_chat_answer_cannot_take_a_file_bound_to_another_question(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, task, question = waiting(rpc, fake_openai)
    file = upload(rpc, session, "bound.txt", b"Bound input.", "text/plain")
    with closing(connect()) as database, database:
        database.execute(
            "INSERT INTO execution_input_files VALUES(?,?,?)", (file, task, "other-question")
        )
    with pytest.raises(RpcError, match="another task or question"):
        rpc.call(
            "task.answer",
            {"task_id": task, "question_id": question, "text": "Read this.", "file_ids": [file]},
        )
    assert len(fake_openai.requests) == 1


def test_question_stopped_during_file_preparation_is_not_admitted(
    rpc: Rpc, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from collections.abc import Sequence

    from atlas.api import message_files as api_files
    from atlas.store import tasks

    session, task, question = waiting(rpc, fake_openai)
    file = upload(rpc, session, "contract.png", PIXEL, "image/png")
    before = rpc.call("session.history", {"session_id": session})
    original = api_files.carried

    async def changed(
        connection: api_files.FilesConnection, session_id: str, ids: Sequence[str]
    ) -> api_files.FilesOnMessage:
        files = await original(connection, session_id, ids)
        tasks.stop(connection.database, task, now=0)
        return files

    monkeypatch.setattr(api_files, "carried", changed)
    assert not rpc.call(
        "task.answer",
        {"task_id": task, "question_id": question, "text": "Read this.", "file_ids": [file]},
    )["accepted"]
    assert rpc.call("session.history", {"session_id": session}) == before
    assert len(fake_openai.requests) == 1


def test_an_answered_question_is_not_asked_again_while_a_connect_card_waits(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, task, question = waiting(rpc, fake_openai)
    fake_openai.reply(
        ToolCall("AskToConnect", {"connector": "hubspot", "why": "to read the contract"})
    )

    assert rpc.call(
        "task.answer", {"task_id": task, "question_id": question, "text": "The new one"}
    )["accepted"]
    rpc.events_until_complete(session_id=session)

    [waits] = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
    assert (waits["status"], waits["wait_reason"]) == ("waiting", "answer")
    assert len(rpc.call("connect_card.list", {"session_id": session})["cards"]) == 1
    asked = rpc.call("task.questions", {"task_id": task})
    assert (asked["question_id"], asked["questions"]) == (None, [])


def test_an_answered_question_is_kept_with_what_was_asked_and_each_answer(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, task, question = waiting(rpc, fake_openai)
    assert rpc.call("task.answered", {"session_id": session}) == {"answered": []}

    fake_openai.reply("Reviewing the new one.")
    assert rpc.call(
        "task.answer",
        {
            "task_id": task,
            "question_id": question,
            "text": "The new one",
            "answers": ["The new one"],
        },
    )["accepted"]
    rpc.events_until_complete(session_id=session)

    [answered] = rpc.call("task.answered", {"session_id": session})["answered"]
    assert answered["task_id"] == task
    assert answered["question_id"] == question
    assert [(q["question"], q["options"]) for q in answered["questions"]] == [
        ("Which contract?", ["The 2025 one", "The new one"])
    ]
    assert answered["answers"] == ["The new one"]
    assert rpc.call("task.answered", {"session_id": "another-chat"}) == {"answered": []}
    # The quiet reply keeps the question id so its settled line can reopen there.
    asking = rpc.call("session.history", {"session_id": session})["messages"][1]
    assert question in asking["call_ids"]
    assert all(part["kind"] != "tool" for part in asking["parts"])


def test_an_answer_sent_as_words_alone_is_its_one_answer(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    session, task, question = waiting(rpc, fake_openai)

    fake_openai.reply("Reviewing the 2025 one.")
    rpc.call("task.answer", {"task_id": task, "question_id": question, "text": "The 2025 one"})
    rpc.events_until_complete(session_id=session)

    [answered] = rpc.call("task.answered", {"session_id": session})["answered"]
    assert answered["answers"] == ["The 2025 one"]
