"""A file a helper made reaches the user when the chat attaches it by its id, the parent sending
what its helpers made, with no cloud computer needed; the helper's earlier attempts stay unseen."""

import time
from contextlib import closing
from typing import Any

import pytest

from atlas.store import published_files, trail
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation, prompt_sent
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD


class _NoCloudComputer:
    def client(self) -> None:
        return None


@pytest.fixture
def fake_cloud_computer() -> Any:
    return _NoCloudComputer()


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _made(name: str) -> published_files.PublishedFile:
    with closing(connect()) as database:
        return next(f for f in published_files.list_files(database) if f.name == name)


def _attach_the_summary(_: Json) -> Json:
    return {"type": "attachment", "url": _made("Deal summary.docx").id}


def _document(name: str) -> Json:
    return {"name": name, "blocks": [{"text": "Acme: 42,000, closing in November."}]}


def test_the_chat_attaches_its_helpers_file_and_only_that_file_shows(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "knowledgeWork",
                "description": "Deal summary",
                "prompt": "Write a one-page Word summary of the Acme deal.",
            },
        ),
        when=_parent,
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "On it.", "end_turn": True}), when=_parent)
    fake_openai.reply(ToolCall("WriteDocument", _document("t1.docx")), when=_child)
    fake_openai.reply(ToolCall("WriteDocument", _document("Deal summary.docx")), when=_child)
    answered = Hold()
    fake_openai.reply(answered, "Status: done\nDeal summary.docx, check passed.", when=_child)
    fake_openai.reply(ToolCall("SendToUser", _attach_the_summary), when=_parent)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here's the summary.", "end_turn": True}),
        when=_parent,
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Make me a one-page Word summary of the Acme deal")
    answered.release()
    rpc.events_until_complete(session_id=session)

    attached = [
        item
        for request in fake_openai.requests
        if _parent(request)
        for item in conversation(request)
        if "output" in item and "sent" in str(item["output"])
    ]
    assert attached, "the attachment was sent"
    shown = [f["name"] for f in rpc.call("artifact.list", {"session_id": session})["files"]]
    assert shown == ["Deal summary.docx"]
    with closing(connect()) as database:
        made = [entry.text for entry in trail.files(database)]
    assert "Deal summary.docx" in made and "t1.docx" not in made


def test_a_file_from_other_work_is_never_attached(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(ToolCall("WriteDocument", _document("Other.docx")))
    fake_openai.reply(ToolCall("SendToUser", {"content": "Made.", "end_turn": True}))
    other = rpc.call("session.create")["session_id"]
    rpc.submit(other, "Make a doc")
    fake_openai.reply(
        ToolCall("SendToUser", lambda _: {"type": "attachment", "url": _made("Other.docx").id})
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "Can't.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Send me the other chat's doc")

    outputs = [str(i["output"]) for i in conversation(fake_openai.requests[-1]) if "output" in i]
    assert any("other work than this chat's" in output for output in outputs)
    assert rpc.call("artifact.list", {"session_id": session})["files"] == []


def test_a_file_the_chat_sent_in_an_earlier_turn_is_sent_again(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    def attach(_: Json) -> Json:
        return {"type": "attachment", "url": _made("Deal summary.md").id}

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "knowledgeWork",
                "description": "Deal summary",
                "prompt": "Write a short Markdown summary of the Acme deal.",
            },
        ),
        when=_parent,
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "On it.", "end_turn": True}), when=_parent)
    fake_openai.reply(
        ToolCall("WriteDocument", {"name": "Deal summary.md", "content": "Acme: 42,000."}),
        when=_child,
    )
    answered = Hold()
    fake_openai.reply(answered, "Status: done\nDeal summary.md, check passed.", when=_child)
    fake_openai.reply(ToolCall("SendToUser", attach), when=_parent)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here it is.", "end_turn": True}), when=_parent
    )
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make me a short summary of the Acme deal")
    answered.release()
    _said(rpc, session, "Here it is.")
    fake_openai.reply(ToolCall("SendToUser", attach), when=_parent)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here it is again.", "end_turn": True}), when=_parent
    )

    rpc.submit(session, "Send me that summary again")
    _said(rpc, session, "Here it is again.")

    last = [request for request in fake_openai.requests if _parent(request)][-1]
    outputs = [str(i["output"]) for i in conversation(last) if "output" in i]
    assert not any("other work than this chat's" in output for output in outputs)
    assert sum('"sent": true' in output for output in outputs) >= 3
    shown = [f["name"] for f in rpc.call("artifact.list", {"session_id": session})["files"]]
    assert shown == ["Deal summary.md"]


def _said(rpc: Rpc, session: str, words: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not any(
        part.get("content") == words
        for message in rpc.call("session.history", {"session_id": session})["messages"]
        for part in message.get("parts", [])
        if part["kind"] == "message"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_a_handed_over_file_shows_in_the_reply_that_sends_it(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    question = {"prompt": "Does this outline work?", "options": [{"label": "Build it"}]}
    fake_openai.reply(ToolCall("SendToUser", {"type": "widget", "widget": question}), when=_parent)
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make me a one-page Word summary of the Acme deal")
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "knowledgeWork",
                "description": "Deal summary",
                "prompt": "Write a one-page Word summary of the Acme deal.",
            },
        ),
        when=_parent,
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "On it.", "end_turn": True}), when=_parent)
    fake_openai.reply(ToolCall("WriteDocument", _document("Deal summary.docx")), when=_child)
    answered = Hold()
    fake_openai.reply(answered, "Status: done\nDeal summary.docx, check passed.", when=_child)
    fake_openai.reply(ToolCall("SendToUser", _attach_the_summary), when=_parent)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here it is.", "end_turn": True}), when=_parent
    )

    rpc.submit(session, "Build it")
    answered.release()
    rpc.events_until_complete(session_id=session)

    messages = rpc.call("session.history", {"session_id": session})["messages"]
    [first_reply, *_] = [m["id"] for m in messages if m["role"] == "atlas"]
    last_reply = messages[-1]["id"]
    assert first_reply != last_reply
    assert _made("Deal summary.docx").reply_id == last_reply


def test_a_helpers_file_from_an_earlier_turn_in_the_same_chat_can_be_attached_later(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    def attach(_: Json) -> Json:
        return {"type": "attachment", "url": _made("RL notes.md").id}

    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "knowledgeWork",
                "description": "Write RL notes",
                "prompt": "Write RL notes Markdown.",
            },
        ),
        when=_parent,
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "On it.", "end_turn": True}), when=_parent)
    fake_openai.reply(
        ToolCall("WriteDocument", {"name": "RL notes.md", "content": "# RL notes"}),
        when=_child,
    )
    answered = Hold()
    fake_openai.reply(answered, "Status: done\nSaved RL notes.md.", when=_child)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Done.", "end_turn": True}), when=_parent
    )
    session = rpc.call("session.create")["session_id"]

    rpc.submit(session, "Write my RL notes")
    answered.release()
    _said(rpc, session, "Done.")

    fake_openai.reply(ToolCall("SendToUser", attach), when=_parent)
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here it is.", "end_turn": True}), when=_parent
    )
    rpc.submit(session, "Where is it?")
    _said(rpc, session, "Here it is.")

    last = [request for request in fake_openai.requests if _parent(request)][-1]
    outputs = [str(i["output"]) for i in conversation(last) if "output" in i]
    assert not any("other work than this chat's" in output for output in outputs)
    shown = [f["name"] for f in rpc.call("artifact.list", {"session_id": session})["files"]]
    assert shown == ["RL notes.md"]
