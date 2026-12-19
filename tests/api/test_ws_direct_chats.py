"""Normal Chats (`direct_chat`): direct streaming replies, persisted thinking traces, per-chat
model/effort overrides, inline tools/approvals/questions/files, and untouched teammate chats."""

from contextlib import closing
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from atlas.harness.prompt import build_system_prompt
from atlas.store import db, sessions
from atlas.store.display_metadata import DisplayMetadata, chat_display_json, display_of
from atlas.store.run_kind import kind_of
from atlas.tools.toolsets import TOOLSETS
from tests.api.google_accounts import connect_google
from tests.api.message_uploads import upload
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, Reasoning, ToolCall, conversation


def test_direct_chat_run_kind_toolset_and_prompt() -> None:
    kind = kind_of("direct_chat")
    assert kind.name == "direct_chat"
    assert kind.own_conversation is True
    assert kind.talks_through_send_to_user is False
    assert kind.users_chat is True

    offered = set(TOOLSETS["direct_chat"])
    assert "AskUserQuestion" in offered
    assert {"ReadMessageFile", "PublishFile", "ShowInfoCards", "WebSearch", "Task"} <= offered
    assert {
        "SearchEmailThreads",
        "DraftExternalMessage",
        "UpdateMemory",
        "UpdateRolodex",
    } <= offered
    assert not offered & {
        "SendToUser",
        "ReactToMessage",
        "UpdateStandingChecks",
        "UpdateLessons",
        "SetWritingFirst",
        "ManagePlaybook",
        "ReadRoutineSource",
        "GenerateBrief",
        "UpdateBriefNotes",
        "CreateTeammate",
        "UpdateTeammateProfile",
        "SendToTeammate",
    }

    with closing(db.connect()) as connection:
        from tests.harness.run_kinds import prompt_of

        prompt, _ = prompt_of(connection, "direct_chat", trigger="chat", toolset="direct_chat")
    assert "Answer the user directly in clear Markdown prose." in prompt
    assert "## Proactivity" in prompt
    assert "- **Closed turns stop cleanly (no extra reads, no offers).**" in prompt
    assert "- **Open turns follow two beats:**" in prompt
    assert "Pull the obvious next fact privately before replying." in prompt
    assert "Close with 1-2 concrete, user-grounded next steps" in prompt
    assert "UpdateOpenItems" in prompt
    assert "Primary teammate and Needs you rather than waking this chat later" in prompt
    assert "UpdateRoutine" in prompt
    assert "Primary teammate now owns it" in prompt
    assert "## Routines and briefs" not in prompt
    assert "SendToUser" not in prompt
    assert "<teammate_identity>" not in prompt
    assert "UpdateLessons" not in prompt
    assert "SetWritingFirst" not in prompt
    assert "that check brings you back to this chat" not in prompt

    slim = build_system_prompt(
        kind=kind,
        trigger="chat",
        model="gpt-6-luna",
        started_at=datetime(2026, 12, 18, 12, 0, tzinfo=UTC),
        zone=None,
        tool_names=offered,
        size="slim",
    )
    assert "Reply directly in clear Markdown prose." in slim
    assert "UpdateOpenItems" in slim
    assert "UpdateRoutine" in slim
    assert "Primary teammate" in slim
    assert "SendToUser" not in slim
    assert "<teammate_identity>" not in slim


def test_display_metadata_round_trips_thoughts_in_chat_display_column() -> None:
    meta = DisplayMetadata(thoughts=("Checking Q1 totals", "Drafting summary"), thought_seconds=2.5)
    raw = chat_display_json(meta)
    assert raw is not None
    restored = display_of(None, raw)
    assert restored.thoughts == ("Checking Q1 totals", "Drafting summary")
    assert restored.thought_seconds == 2.5


def test_direct_chat_streams_deltas_tools_and_persists_thinking_traces(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    thinking = Reasoning(
        "enc-direct-1",
        summary=(
            "**Checking the weather**\n\nNeed to look up the forecast first.",
            "**Calling tool_describe**\n\nInternal note naming a tool.",
        ),
    )
    fake_openai.reply(
        thinking,
        ToolCall("WebSearch", {"query": "Paris weather"}, call_id="call-web-1"),
    )
    fake_openai.reply(
        Reasoning("enc-direct-2", summary=("**Summarizing forecast**\n\nReady to reply.",)),
        "It is **sunny** in Paris.",
    )

    session_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    events = rpc.submit(session_id, "What is the weather in Paris?")

    types = [event["type"] for event in events]
    assert "message.delta" in types
    assert "tool.start" in types
    assert "tool.complete" in types
    assert "reasoning.thought" in types
    assert "message.sent" not in types
    assert fake_openai.requests[0]["reasoning"] == {"effort": "high", "summary": "auto"}

    thought_texts = [e["payload"]["text"] for e in events if e["type"] == "reasoning.thought"]
    assert thought_texts == ["Checking the weather", "Summarizing forecast"]
    assert events[-1]["payload"]["text"] == "It is **sunny** in Paris."

    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert [m["role"] for m in history] == ["rep", "atlas"]
    atlas_msg = history[1]
    assert atlas_msg["text"] == "It is **sunny** in Paris."
    assert atlas_msg["thoughts"] == ["Checking the weather", "Summarizing forecast"]
    assert atlas_msg["thought_seconds"] is not None
    assert atlas_msg["thought_seconds"] >= 0.0

    listed = rpc.call("session.list")["sessions"]
    [entry] = [s for s in listed if s["id"] == session_id]
    assert entry["chat_mode"] == "direct"
    assert entry["last_reply_at"] is not None


def test_direct_chat_inflight_accumulates_thoughts_on_resume(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    hold = Hold()
    fake_openai.reply(
        Reasoning("enc-live", summary=("**Planning the answer**\n\nChecking details.",)),
        hold,
        "Done answering.",
    )
    session_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    rpc.call("prompt.submit", {"session_id": session_id, "text": "Help me plan."})
    hold.wait_reached()
    clock.now += timedelta(seconds=2)

    resumed = rpc.call("session.resume", {"session_id": session_id})
    assert resumed["running"] is True
    assert resumed["inflight"] is not None
    assert [t["text"] for t in resumed["inflight"]["thoughts"]] == ["Planning the answer"]
    assert resumed["inflight"]["thought_seconds"] is not None

    hold.release()
    events = rpc.events_until_complete()
    assert events[-1]["payload"]["text"] == "Done answering."


def test_per_session_model_and_effort_overrides_and_mid_chat_switch(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        Reasoning("enc-model-a", summary=("**Working on model A**\n\nThinking.",)),
        "First answer on gpt-5.6-luna.",
    )
    fake_openai.reply("Second answer after set_model.")
    fake_openai.reply("Third answer after prompt.submit override.")

    session_id = rpc.call(
        "session.create",
        {
            "chat_mode": "direct",
            "model_override": "gpt-5.6-luna",
            "effort_override": "medium",
        },
    )["session_id"]

    updated_before_first = rpc.call(
        "session.set_model",
        {
            "request_key": "set-before-first",
            "session_id": session_id,
            "effort_override": "low",
        },
    )
    assert updated_before_first == {
        "model_override": "gpt-5.6-luna",
        "effort_override": "low",
    }

    rpc.submit(session_id, "Turn one")
    assert fake_openai.requests[0]["model"] == "gpt-5.6-luna"
    assert fake_openai.requests[0]["reasoning"] == {"effort": "low", "summary": "auto"}

    listed = rpc.call("session.list")["sessions"]
    [entry] = [s for s in listed if s["id"] == session_id]
    assert entry["chat_mode"] == "direct"
    assert entry["model_override"] == "gpt-5.6-luna"
    assert entry["effort_override"] == "low"

    updated_mid_chat = rpc.call(
        "session.set_model",
        {
            "request_key": "set-mid-chat",
            "session_id": session_id,
            "model_override": "gpt-6-luna",
            "effort_override": "none",
        },
    )
    assert updated_mid_chat == {"model_override": "gpt-6-luna", "effort_override": "none"}

    rpc.submit(session_id, "Turn two")
    second_req = fake_openai.requests[1]
    assert second_req["model"] == "gpt-6-luna"
    assert second_req["reasoning"] == {"effort": "none"}
    assert [item for item in second_req["input"] if item["type"] == "reasoning"] == []

    rpc.call(
        "prompt.submit",
        {
            "session_id": session_id,
            "text": "Turn three",
            "model_override": "gpt-5.6-luna",
            "effort_override": "high",
        },
    )
    rpc.events_until_complete()
    third_req = fake_openai.requests[2]
    assert third_req["model"] == "gpt-5.6-luna"
    assert third_req["reasoning"] == {"effort": "high", "summary": "auto"}

    with closing(db.connect()) as connection:
        stored = sessions.find_session(connection, session_id)
    assert stored is not None
    assert stored.chat_mode == "direct"
    assert stored.model_override == "gpt-5.6-luna"
    assert stored.effort_override == "high"


def test_direct_chat_supports_approval_cards_questions_and_file_attachments(
    client: TestClient, fake_google: FakeGoogle, fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    connect_google(rpc, client, fake_google, "rowan@acme.com")
    session_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    file_id = upload(rpc, session_id, "notes.txt", b"Q4 revenue grew 22%.", "text/plain")

    fake_openai.reply(ToolCall("ReadMessageFile", {"file_id": file_id}, call_id="call-read-1"))
    fake_openai.reply(
        ToolCall(
            "DraftExternalMessage",
            {
                "platform": "email",
                "to": ["alex@acme.com"],
                "subject": "Q4 Update",
                "body": "Q4 revenue grew 22%.",
            },
            call_id="call-draft-1",
        )
    )
    fake_openai.reply("I read notes.txt and prepared the email draft for your review.")

    rpc.call(
        "prompt.submit",
        {"session_id": session_id, "text": "Draft an email from notes.txt", "file_ids": [file_id]},
    )
    events = rpc.events_until_complete()

    approval_events = [e for e in events if e["type"] == "approval.request"]
    assert len(approval_events) == 1
    assert approval_events[0]["payload"]["card"]["kind"] == "email.send"
    tool_outputs = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item["type"] == "function_call_output" and item["call_id"] == "call-read-1"
    ]
    assert tool_outputs and "Q4 revenue grew 22%." in tool_outputs[0]

    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "questions": [
                    {
                        "id": "tone",
                        "question": "Which tone do you prefer?",
                        "options": [
                            {"label": "Concise", "value": "concise"},
                            {"label": "Detailed", "value": "detailed"},
                        ],
                    }
                ]
            },
            call_id="call-ask-1",
        )
    )
    question_events = rpc.submit(session_id, "Can you rewrite it?")
    asked = [e for e in question_events if e["type"] == "questions.asked"]
    assert len(asked) == 1
    assert asked[0]["payload"]["questions"][0]["question"] == "Which tone do you prefer?"


def test_legacy_teammate_chat_remains_unchanged(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Legacy teammate reply.", "end_turn": True},
            call_id="call-send-1",
        )
    )
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Hello teammate")

    types = [event["type"] for event in events]
    assert "message.sent" in types
    assert "message.delta" not in types

    listed = rpc.call("session.list")["sessions"]
    [entry] = [s for s in listed if s["id"] == session_id]
    assert entry["chat_mode"] == "teammate"
    assert entry["model_override"] is None
    assert entry["effort_override"] is None
