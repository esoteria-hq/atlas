"""A published file's `reply_id` matches the `session.history` reply being written, even when a
task spans multiple user turns or a reply contains corrections, hidden wakes or posted messages."""

import hashlib
import shutil
from contextlib import closing

import pytest

from atlas.api.history import history_messages
from atlas.store import published_files, sessions, tasks
from atlas.store.db import connect
from tests.api.rpc import Json, Rpc
from tests.api.test_ws_canvases import PIPELINE
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, prompt_sent
from tests.fakes.side_calls import is_side_call

_NEEDS_NODE = pytest.mark.skipif(shutil.which("node") is None, reason="Canvases compile with Node")


def _child(body: Json) -> bool:
    return "Your assignment:" in prompt_sent(body)


def _parent(body: Json) -> bool:
    return not _child(body) and not is_side_call(body)


def _publish(
    session_id: str, task_id: str, name: str, body: bytes = b"hello", *, now: float = 100.0
) -> published_files.PublishedFile:
    with closing(connect()) as database:
        return published_files.publish(
            database,
            task_id=task_id,
            session_id=session_id,
            name=name,
            content=body,
            digest=hashlib.sha256(body).hexdigest(),
            now=now,
        )


@_NEEDS_NODE
def test_canvas_written_after_a_follow_up_on_a_waiting_helper_attaches_to_the_second_reply(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    held_child = Hold()
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "I'll verify the IPL winners first.", "end_turn": False},
        ),
        when=_parent,
    )
    fake_openai.reply(
        ToolCall(
            "Task",
            {
                "subagent_type": "executor",
                "description": "Verify IPL finals",
                "prompt": "Verify IPL winners.",
            },
        ),
        when=_parent,
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "Checking the finals archive now.", "end_turn": True},
        ),
        when=_parent,
    )
    fake_openai.reply(held_child, "Verified IPL finals and Orange/Purple Caps.", when=_child)
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"content": "I'll include Orange and Purple Cap holders too.", "end_turn": True},
        ),
        when=_parent,
    )
    fake_openai.reply(
        ToolCall("WriteCanvas", {"title": "IPL winners and cap holders", "contents": PIPELINE}),
        when=_parent,
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "The Canvas is ready.", "end_turn": True}),
        when=_parent,
    )

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make a Canvas of IPL winners")
    rpc.submit(session, "and also include orange and purple holders")
    held_child.release()
    rpc.events_until_complete(session_id=session)

    messages = rpc.call("session.history", {"session_id": session})["messages"]
    atlas_replies = [m["id"] for m in messages if m["role"] == "atlas"]
    assert len(atlas_replies) == 2
    [card] = rpc.call("artifact.list", {"session_id": session})["files"]
    assert card["reply_id"] == atlas_replies[-1]


@_NEEDS_NODE
def test_canvas_written_after_answering_a_widget_question_attaches_to_the_second_reply(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    question = {
        "prompt": "Include Orange and Purple Caps?",
        "options": [{"label": "Yes", "value": "Yes, include both"}],
    }
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "I'll draft the IPL Canvas."}),
        ToolCall("SendToUser", {"type": "widget", "widget": question}),
        when=_parent,
    )
    fake_openai.reply(
        ToolCall("WriteCanvas", {"title": "IPL winners", "contents": PIPELINE}),
        when=_parent,
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here is the Canvas.", "end_turn": True}),
        when=_parent,
    )

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make an IPL Canvas")
    rpc.submit(session, "Yes")

    messages = rpc.call("session.history", {"session_id": session})["messages"]
    atlas_replies = [m["id"] for m in messages if m["role"] == "atlas"]
    assert len(atlas_replies) == 2
    [card] = rpc.call("artifact.list", {"session_id": session})["files"]
    assert card["reply_id"] == atlas_replies[-1]


def test_published_and_handed_over_files_match_history_reply_id_after_out_of_band_correction(
    isolated_home: object,
) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="m", now=1.0)
        sessions.create_session(database, "helper", source="chat", model="m", now=1.0)
        asked = sessions.add_message(
            database, "chat", sessions.Message("user", "Build report"), now=1.0
        )
        task = tasks.begin(
            database,
            session_id="chat",
            message_id=asked,
            instruction="Build report",
            trigger="chat",
            toolset="chat",
            owner="w",
            now=1.0,
        )
        first_assistant = sessions.add_message(
            database,
            "chat",
            sessions.Message("assistant", "Starting."),
            now=2.0,
            task_id=task.id,
        )
        sessions.add_message(
            database,
            "chat",
            sessions.Message(
                "user",
                "Also add cap holders",
                display_metadata=sessions.DisplayMetadata(out_of_band=True),
            ),
            now=3.0,
            task_id=task.id,
        )
        sessions.add_message(
            database,
            "chat",
            sessions.Message("assistant", "Added cap holders."),
            now=4.0,
            task_id=task.id,
        )
        helper_asked = sessions.add_message(
            database, "helper", sessions.Message("user", "Draft file"), now=2.0
        )
        helper_task = tasks.begin(
            database,
            session_id="helper",
            message_id=helper_asked,
            instruction="Draft file",
            trigger="chat",
            toolset="child",
            owner="w",
            now=2.0,
            parent_id=task.id,
        )
        sessions.add_message(
            database,
            "helper",
            sessions.Message("assistant", "Drafted."),
            now=3.0,
            task_id=helper_task.id,
        )
        history = history_messages(sessions.display_history(database, "chat"))
        helper_file = published_files.publish(
            database,
            task_id=helper_task.id,
            session_id="helper",
            name="helper.md",
            content=b"from helper",
            digest=hashlib.sha256(b"from helper").hexdigest(),
            now=4.0,
        )
        handed = published_files.hand_over(
            database, helper_file.id, task_id=task.id, session_id="chat"
        )

    direct = _publish("chat", task.id, "direct.canvas.tsx", b"export default () => null;", now=5.0)

    expected_reply = [m.id for m in history if m.role == "atlas"][-1]
    assert expected_reply == first_assistant
    assert direct.reply_id == expected_reply
    assert handed.reply_id == expected_reply


@pytest.mark.parametrize("shape", ["hidden_wake", "posted_reply", "deactivated_earlier_reply"])
def test_published_file_matches_history_reply_id_across_reply_boundaries(
    isolated_home: object, shape: str
) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "chat", source="chat", model="m", now=1.0)
        asked = sessions.add_message(
            database, "chat", sessions.Message("user", "Initial ask"), now=1.0
        )
        task = tasks.begin(
            database,
            session_id="chat",
            message_id=asked,
            instruction="Initial ask",
            trigger="chat",
            toolset="chat",
            owner="w",
            now=1.0,
        )
        old_assistant = sessions.add_message(
            database,
            "chat",
            sessions.Message("assistant", "First reply."),
            now=2.0,
            task_id=task.id,
        )
        if shape == "hidden_wake":
            sessions.add_message(
                database,
                "chat",
                sessions.Message(
                    "user",
                    "Comeback wake",
                    display_metadata=sessions.DisplayMetadata(hidden=True),
                ),
                now=3.0,
                task_id=task.id,
            )
            sessions.add_message(
                database,
                "chat",
                sessions.Message("assistant", "Following up."),
                now=4.0,
                task_id=task.id,
            )
        elif shape == "posted_reply":
            sessions.add_message(
                database,
                "chat",
                sessions.Message(
                    "assistant",
                    "Posted update.",
                    display_metadata=sessions.DisplayMetadata(posted=True),
                ),
                now=3.0,
                task_id=task.id,
            )
        else:
            database.execute("UPDATE messages SET active = 0 WHERE id = ?", (old_assistant,))
            database.commit()
            sessions.add_message(
                database,
                "chat",
                sessions.Message("assistant", "Regenerated reply."),
                now=3.0,
                task_id=task.id,
            )
        history = history_messages(sessions.display_history(database, "chat"))

    published = _publish("chat", task.id, f"{shape}.canvas.tsx", b"export default () => null;")
    expected_reply = [m.id for m in history if m.role == "atlas"][-1]
    assert published.reply_id == expected_reply
