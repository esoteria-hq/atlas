"""A published file's `reply_id` matches the `session.history` reply being written, even when a
task spans multiple user turns or a reply contains corrections, hidden wakes or posted messages."""

import hashlib
import json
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


def test_doc_written_after_answering_a_widget_question_attaches_to_the_second_reply(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    question = {
        "prompt": "Include cap holders in the Doc?",
        "options": [{"label": "Yes", "value": "Yes, include cap holders"}],
    }
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "I'll draft the Doc."}),
        ToolCall("SendToUser", {"type": "widget", "widget": question}),
        when=_parent,
    )
    fake_openai.reply(
        ToolCall(
            "WriteDoc",
            {"title": "IPL winners", "body": "# IPL winners\n\nIncludes Orange and Purple Caps."},
        ),
        when=_parent,
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here is the Doc.", "end_turn": True}),
        when=_parent,
    )

    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Make a Doc of IPL winners")
    rpc.submit(session, "Yes")

    messages = rpc.call("session.history", {"session_id": session})["messages"]
    atlas_replies = [m["id"] for m in messages if m["role"] == "atlas"]
    assert len(atlas_replies) == 2
    [card] = rpc.call("artifact.list", {"session_id": session})["files"]
    assert card["kind"] == "doc"
    assert card["reply_id"] == atlas_replies[-1]


def test_resuming_a_comeback_task_with_a_user_follow_up_does_not_mark_it_as_a_comeback(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    from atlas.store import open_items

    question = {
        "prompt": "Want me to update the table too?",
        "options": [{"label": "Yes", "value": "Yes, update it"}],
    }
    session = rpc.call("session.create")["session_id"]
    with closing(connect()) as database:
        sessions.create_session(database, session, source="chat", model="m", now=1.0)
        item = open_items.add(
            database,
            {
                "goal_key": "ipl-check",
                "text": "Check IPL results",
                "done_when": "Checked",
                "next": "Follow up",
                "waiting_on": "atlas",
                "check_at": 100.0,
            },
            evidence="IPL check",
            task_id="seed-origin",
            now=1.0,
        )
        wake = sessions.add_message(
            database,
            session,
            sessions.Message(
                "user",
                "Comeback wake",
                display_metadata=sessions.DisplayMetadata(hidden=True),
            ),
            now=2.0,
        )
        task = tasks.begin(
            database,
            session_id=session,
            message_id=wake,
            instruction="Comeback wake",
            trigger="chat",
            toolset="chat",
            owner="seed",
            now=2.0,
        )
        database.execute(
            "INSERT INTO proactive_observations"
            " (id, source, connection_id, resource, version, occurred_at, received_at,"
            " context_json, task_id)"
            " VALUES ('obs-1', 'atlas.check', 'atlas', ?, '1', 2.0, 2.0, ?, ?)",
            (item.id, f'{{"item": "{item.id}"}}', task.id),
        )
        sessions.add_message(
            database,
            session,
            sessions.Message(
                "assistant",
                "",
                tool_calls=[
                    sessions.ToolCall("c1", "SendToUser", '{"content": "Checked the IPL table."}'),
                    sessions.ToolCall(
                        "c2",
                        "SendToUser",
                        json.dumps({"type": "widget", "widget": question}),
                    ),
                ],
                display_metadata=sessions.DisplayMetadata(private=True),
            ),
            now=3.0,
            task_id=task.id,
        )
        sessions.add_message(
            database,
            session,
            sessions.Message(
                "tool",
                '{"sent": true}',
                tool_call_id="c1",
                tool_name="SendToUser",
                display_metadata=sessions.DisplayMetadata(ok=True),
            ),
            now=3.0,
            task_id=task.id,
        )
        sessions.add_message(
            database,
            session,
            sessions.Message(
                "tool",
                '{"message": "Asked", "turn": "ended"}',
                tool_call_id="c2",
                tool_name="SendToUser",
                display_metadata=sessions.DisplayMetadata(ok=True),
            ),
            now=3.0,
            task_id=task.id,
        )
        tasks.finish(database, task, "waiting", now=3.0, wait_reason="answer")
        database.commit()

    held = Hold()
    fake_openai.reply(
        held,
        ToolCall("SendToUser", {"content": "Updated the table.", "end_turn": True}),
        when=_parent,
    )

    rpc.call("prompt.submit", {"session_id": session, "text": "Yes"})
    held.wait_reached()
    resumed = rpc.call("session.resume", {"session_id": session})
    held.release()
    rpc.events_until_complete(session_id=session)

    assert resumed["inflight"] is not None
    assert resumed["inflight"]["comeback"] is None
