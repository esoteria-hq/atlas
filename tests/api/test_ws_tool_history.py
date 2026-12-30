"""Tool steps in a stored session: what a reopened session shows, and edits that replace them."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from tests.api.rep_client import rep_client
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, Reasoning, ToolCall, conversation

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


OCT_9_3PM = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()
REMEMBER = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
FORGET = {"action": "forget", "section": "Notes", "fact": "quarterly quota"}


def _history(rpc: Rpc, session_id: str) -> list[Json]:
    messages: list[Json] = rpc.call("session.history", {"session_id": session_id})["messages"]
    return messages


def _remember_the_nordics(fake_openai: FakeOpenAI, rpc: Rpc) -> str:
    fake_openai.reply(
        Reasoning("enc-1"),
        "Saving that.",
        ToolCall("UpdateMemory", REMEMBER, call_id="call-1"),
        ToolCall("UpdateMemory", FORGET, call_id="call-2"),
    )
    fake_openai.reply("Got it: you cover the Nordics.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Remember that I cover the Nordics, and forget my quota")
    return session_id


def test_the_history_shows_a_reply_with_its_words_and_tool_steps_in_order(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _remember_the_nordics(fake_openai, rpc)

    history = _history(rpc, session_id)

    asked, reply = history
    assert (asked["role"], asked["text"], asked["parts"]) == (
        "rep",
        "Remember that I cover the Nordics, and forget my quota",
        [],
    )
    assert reply["role"] == "atlas"
    assert reply["text"] == "Got it: you cover the Nordics."
    assert reply["created_at"] == OCT_9_3PM
    assert reply["id"] > asked["id"]
    assert reply["parts"] == [
        {"kind": "text", "text": "Saving that."},
        {
            "kind": "tool",
            "tool_call_id": "call-1",
            "name": "UpdateMemory",
            "arguments": REMEMBER,
            "doing": "Remembering “Covers the Nordics.” about you",
            "did": "Remembered “Covers the Nordics.” about you",
            "ok": True,
            "summary": "Entry added.",
            "at": OCT_9_3PM,
            "info_cards": [],
            "output": "",
            "detail": None,
        },
        {
            "kind": "tool",
            "tool_call_id": "call-2",
            "name": "UpdateMemory",
            "arguments": FORGET,
            "doing": "Forgetting something about you",
            "did": "Forgot something about you",
            "ok": False,
            "summary": (
                "No entry matched 'quarterly quota'. Retry the forget with the text copied "
                "verbatim from the intended entry."
            ),
            "at": OCT_9_3PM,
            "info_cards": [],
            "output": "",
            "detail": None,
        },
        {"kind": "text", "text": "Got it: you cover the Nordics."},
    ]


def test_each_live_step_says_when_it_started_and_when_it_finished(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(ToolCall("UpdateMemory", REMEMBER, call_id="call-1"))
    fake_openai.reply("Saved.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Remember that I cover the Nordics")

    steps = [e["payload"] for e in events if e["type"] in ("tool.start", "tool.complete")]
    assert [(step["tool_call_id"], step["at"]) for step in steps] == [
        ("call-1", OCT_9_3PM),
        ("call-1", OCT_9_3PM),
    ]


def test_a_session_reopened_after_a_restart_still_shows_its_tool_steps(
    fake_openai: FakeOpenAI, client: TestClient, clock: MovableClock
) -> None:
    with client.websocket_connect("/ws") as socket:
        session_id = _remember_the_nordics(fake_openai, Rpc(socket))

    with (
        rep_client(create_app(openai=fake_openai.client(), clock=clock)) as restarted,
        restarted.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        rpc.call("session.resume", {"session_id": session_id})
        [_, reply] = _history(rpc, session_id)

    assert [(part["kind"], part.get("ok")) for part in reply["parts"]] == [
        ("text", None),
        ("tool", True),
        ("tool", False),
        ("text", None),
    ]


def test_an_edit_takes_the_replaced_runs_tool_calls_and_results_out_too(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id = _remember_the_nordics(fake_openai, rpc)
    [asked, _] = _history(rpc, session_id)
    fake_openai.reply("Noted: you cover the Baltics.")

    rpc.call(
        "prompt.submit",
        {
            "session_id": session_id,
            "text": "Remember that I cover the Baltics",
            "truncate_before_message_id": asked["id"],
            "confirm_truncate": True,
        },
    )
    rpc.events_until_complete()

    edited = conversation(fake_openai.requests[-1])
    assert [item.get("type") for item in edited] == ["message"]
    assert [(m["role"], m["text"], m["parts"]) for m in _history(rpc, session_id)] == [
        ("rep", "Remember that I cover the Baltics", []),
        (
            "atlas",
            "Noted: you cover the Baltics.",
            [{"kind": "text", "text": "Noted: you cover the Baltics."}],
        ),
    ]


def test_a_client_that_joins_mid_run_gets_the_tool_steps_so_far(
    fake_openai: FakeOpenAI, client: TestClient, rpc: Rpc
) -> None:
    hold = Hold()
    fake_openai.reply("Saving that.", ToolCall("UpdateMemory", REMEMBER, call_id="call-1"))
    fake_openai.reply(hold, "Got it.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "I cover the Nordics"})
    hold.wait_reached()

    with client.websocket_connect("/ws") as other_socket:
        joined = Rpc(other_socket).call("session.resume", {"session_id": session_id})
    hold.release()
    rpc.events_until_complete()

    assert joined["inflight"] == {
        "prompt": "I cover the Nordics",
        "text": "Saving that.",
        "parts": [
            {"kind": "text", "text": "Saving that."},
            {
                "kind": "tool",
                "tool_call_id": "call-1",
                "name": "UpdateMemory",
                "arguments": REMEMBER,
                "doing": "Remembering “Covers the Nordics.” about you",
                "did": "Remembered “Covers the Nordics.” about you",
                "ok": True,
                "summary": "Entry added.",
                "at": OCT_9_3PM,
                "info_cards": [],
                "output": "",
                "detail": None,
            },
        ],
        "waiting": None,
        "call_ids": [],
        "status_line": None,
        "on_cloud_computer": False,
        "comeback": None,
        "thoughts": [],
        "thought_seconds": None,
    }


def test_history_keeps_code_step_detail_when_a_handoff_sits_before_the_tool_result() -> None:
    import json

    from atlas.api.contracts.stored_sessions import HistoryToolStep
    from atlas.api.contracts.teammates import MessageHandoffView
    from atlas.api.history import history_messages
    from atlas.store.sessions import DisplayMessage, DisplayMetadata
    from atlas.store.sessions import ToolCall as StoredToolCall

    handoff = MessageHandoffView(
        direction="outgoing",
        from_teammate_id="t1",
        from_teammate_name="Coder",
        to_teammate_id="t2",
        to_teammate_name="Reviewer",
        title="Review edit",
    ).model_dump_json()

    shown = history_messages(
        [
            DisplayMessage(id=1, role="user", content="Edit app.py", created_at=1.0),
            DisplayMessage(
                id=2,
                role="assistant",
                content="",
                created_at=2.0,
                tool_calls=[
                    StoredToolCall(
                        call_id="call-edit",
                        name="CodeEdit",
                        arguments=json.dumps({"path": "app.py"}),
                    )
                ],
            ),
            DisplayMessage(
                id=3,
                role="assistant",
                content="Handed off to Reviewer.",
                created_at=3.0,
                display_metadata=DisplayMetadata(posted=True),
                handoff_json=handoff,
            ),
            DisplayMessage(
                id=4,
                role="tool",
                content=json.dumps({"path": "app.py", "diff": "+x = 1", "added": 1, "removed": 0}),
                created_at=4.0,
                tool_call_id="call-edit",
                display_metadata=DisplayMetadata(ok=True, summary="Edited app.py"),
            ),
        ]
    )

    reply = shown[1]
    [step] = [part for part in reply.parts if isinstance(part, HistoryToolStep)]
    assert step.ok is True
    assert step.detail is not None
    assert step.detail.kind == "edit"
    assert step.detail.path == "app.py"
