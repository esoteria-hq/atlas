"""Teammates over WebSocket: RPCs, prompt injection freshness, and two-tier memory isolation."""

from __future__ import annotations

import json
from contextlib import closing
from typing import Any

import pytest

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import db, routines, sessions, teammate_memories, teammates
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


def _all_request_text(request: dict[str, Any]) -> str:
    return json.dumps(request, ensure_ascii=False)


def test_teammate_ws_rpcs_lifecycle_and_changed_events(rpc: Rpc) -> None:
    assert rpc.call("session.list")["sessions"] == []

    listed = rpc.call("teammate.list")["teammates"]
    assert len(listed) == 1
    primary = listed[0]
    assert primary["name"] == "Primary"
    assert primary["is_primary"] is True
    assert primary["label"] == "Primary"

    created = rpc.call(
        "teammate.create",
        {
            "request_key": "tm-create-1",
            "name": "Grok Bot",
            "label": "Research",
            "description": "Summarize AI papers every morning.",
            "avatar_color": "amber",
            "avatar_shape": "square",
            "model_override": "gpt-5.6-luna",
            "effort_override": "medium",
        },
    )["teammate"]
    assert created["name"] == "Grok Bot"
    assert created["is_primary"] is False
    assert created["model_override"] == "gpt-5.6-luna"
    assert created["effort_override"] == "medium"

    fetched = rpc.call("teammate.get", {"id": created["id"]})["teammate"]
    assert fetched["id"] == created["id"]
    assert fetched["session_id"] == created["session_id"]

    updated = rpc.call(
        "teammate.update",
        {
            "request_key": "tm-update-1",
            "id": created["id"],
            "description": "Always answer in three crisp bullet points.",
            "pinned": True,
            "model_override": None,
        },
    )["teammate"]
    assert updated["description"] == "Always answer in three crisp bullet points."
    assert updated["pinned"] is True
    assert updated["model_override"] is None

    with closing(db.connect()) as database:
        teammate_memories.write_fact(
            database, created["id"], "User likes ArXiv links included.", now=1_797_600_000.0
        )
        routine = routines.save(
            database,
            routine_id=None,
            name="Daily AI scan",
            instruction="Check new papers.",
            schedule="0 9 * * *",
            timezone="UTC",
            enabled=True,
            next_at=1_797_700_000.0,
            now=1_797_600_000.0,
        )
        routines.set_teammate(database, routine.id, created["id"])

    listed_routines = rpc.call("routine.list")["routines"]
    [owned_routine] = [r for r in listed_routines if r["id"] == routine.id]
    assert owned_routine["teammate_id"] == created["id"]

    memories = rpc.call("teammate.memories", {"id": created["id"]})["memories"]
    assert len(memories) == 1
    assert memories[0]["fact"] == "User likes ArXiv links included."

    reset = rpc.call("teammate.reset", {"request_key": "tm-reset-1", "id": created["id"]})[
        "teammate"
    ]
    assert reset["session_id"] != created["session_id"]
    assert reset["memory_count"] == 1
    assert reset["routine_count"] == 1

    promoted = rpc.call(
        "teammate.set_primary", {"request_key": "tm-primary-1", "id": created["id"]}
    )["teammate"]
    assert promoted["is_primary"] is True

    deleted = rpc.call("teammate.delete", {"request_key": "tm-del-1", "id": primary["id"]})
    assert deleted == {"deleted_id": primary["id"]}

    with pytest.raises(RpcError) as sole_err:
        rpc.call("teammate.delete", {"request_key": "tm-del-sole", "id": created["id"]})
    assert sole_err.value.code == RpcErrorCode.INVALID_PARAMS


def test_teammate_prompt_injection_description_freshness_and_direct_chat_isolation(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    bot = rpc.call(
        "teammate.create",
        {
            "request_key": "tm-prompt-bot",
            "name": "Grok Bot",
            "label": "Analyst",
            "description": "Always start replies with ALPHA-PROTOCOL.",
        },
    )["teammate"]

    with closing(db.connect()) as database:
        teammate_memories.write_fact(
            database, bot["id"], "Tracks semiconductor earnings.", now=1_797_600_000.0
        )
        routine = routines.save(
            database,
            routine_id=None,
            name="Chip watch",
            instruction="Check TSMC news.",
            schedule="0 8 * * *",
            timezone="UTC",
            enabled=True,
            next_at=1_797_700_000.0,
            now=1_797_600_000.0,
        )
        routines.set_teammate(database, routine.id, bot["id"])

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "ALPHA-PROTOCOL ready.", "end_turn": True},
            call_id="call-send-1",
        )
    )
    rpc.call("session.resume", {"session_id": bot["session_id"]})
    rpc.submit(bot["session_id"], "Give me a status check.")

    first_session_context = json.dumps(fake_openai.requests[0]["input"][0], ensure_ascii=False)
    assert "<teammate_identity>" in first_session_context
    assert "Grok Bot" in first_session_context
    assert "Always start replies with ALPHA-PROTOCOL." in first_session_context
    assert "Tracks semiconductor earnings." in first_session_context
    assert "Chip watch" in first_session_context
    assert "## Team roster" in first_session_context
    assert "Primary" in first_session_context
    assert "Two-tier memory" in first_session_context

    listed_sessions = rpc.call("session.list")["sessions"]
    [bot_session_entry] = [s for s in listed_sessions if s["id"] == bot["session_id"]]
    assert bot_session_entry["teammate_id"] == bot["id"]

    rpc.call(
        "teammate.update",
        {
            "request_key": "tm-update-desc",
            "id": bot["id"],
            "description": "Always start replies with OMEGA-PROTOCOL.",
        },
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "OMEGA-PROTOCOL ready.", "end_turn": True},
            call_id="call-send-2",
        )
    )
    rpc.submit(bot["session_id"], "Another update please.")

    second_session_context = json.dumps(fake_openai.requests[1]["input"][0], ensure_ascii=False)
    assert "Always start replies with OMEGA-PROTOCOL." in second_session_context
    assert "ALPHA-PROTOCOL" not in second_session_context

    fake_openai.reply("Direct chat reply.")
    direct_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    rpc.submit(direct_id, "Just a normal chat question.")
    direct_request = _all_request_text(fake_openai.requests[2])
    assert "<teammate_identity>" not in direct_request
    assert "OMEGA-PROTOCOL" not in direct_request


def test_shared_memory_flows_between_direct_chat_and_teammate_while_private_stays_isolated(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    bot = rpc.call(
        "teammate.create",
        {"request_key": "tm-mem-bot", "name": "Sales Bot", "label": "Sales"},
    )["teammate"]
    other_bot = rpc.call(
        "teammate.create",
        {"request_key": "tm-mem-other", "name": "Design Bot", "label": "Design"},
    )["teammate"]

    direct_id = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Facts", "fact": "Acme headquarters is in Denver."},
            call_id="call-direct-mem",
        )
    )
    fake_openai.reply("Noted that Acme is in Denver.")
    rpc.submit(direct_id, "Remember that Acme headquarters is in Denver.")

    rpc.call("session.resume", {"session_id": bot["session_id"]})
    fake_openai.reply(
        ToolCall(
            "UpdateMemory",
            {
                "action": "write",
                "scope": "teammate",
                "memory_kind": "profile",
                "fact": "SALES-PRIVATE-PLAYBOOK: always lead with ROI.",
            },
            call_id="call-tm-private",
        ),
        ToolCall(
            "UpdateMemory",
            {
                "action": "write",
                "scope": "shared",
                "section": "Facts",
                "fact": "Acme CFO is Morgan Lee.",
            },
            call_id="call-tm-shared",
        ),
    )
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Saved both memories.", "end_turn": True},
            call_id="call-tm-send",
        )
    )
    rpc.submit(bot["session_id"], "Save our sales rule and note Acme's CFO is Morgan Lee.")

    bot_req_text = _all_request_text(fake_openai.requests[2])
    assert "Acme headquarters is in Denver." in bot_req_text

    direct_check = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    fake_openai.reply("Checking Acme CFO.")
    rpc.submit(direct_check, "Who is Acme's CFO?")
    direct_check_text = _all_request_text(fake_openai.requests[-1])
    assert "Acme CFO is Morgan Lee." in direct_check_text
    assert "via Sales Bot" in direct_check_text
    assert "SALES-PRIVATE-PLAYBOOK" not in direct_check_text

    rpc.call("session.resume", {"session_id": other_bot["session_id"]})
    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Design Bot ready.", "end_turn": True},
            call_id="call-other-send",
        )
    )
    rpc.submit(other_bot["session_id"], "What do you know about Acme?")
    other_text = _all_request_text(fake_openai.requests[-1])
    assert "Acme CFO is Morgan Lee." in other_text
    assert "SALES-PRIVATE-PLAYBOOK" not in other_text

    rpc.call("teammate.delete", {"request_key": "tm-del-sales", "id": bot["id"]})
    direct_after = rpc.call("session.create", {"chat_mode": "direct"})["session_id"]
    fake_openai.reply("After deletion.")
    rpc.submit(direct_after, "What do you know about Acme now?")
    after_text = _all_request_text(fake_openai.requests[-1])
    assert "Acme headquarters is in Denver." in after_text
    assert "Acme CFO is Morgan Lee." not in after_text


def test_history_message_exposes_structured_handoff(rpc: Rpc) -> None:
    bot = rpc.call("teammate.create", {"request_key": "tm-handoff", "name": "Support Bot"})[
        "teammate"
    ]
    handoff = {
        "direction": "incoming",
        "from_teammate_id": "tm_primary",
        "from_teammate_name": "Atlas",
        "to_teammate_id": bot["id"],
        "to_teammate_name": "Support Bot",
        "title": "Escalate billing ticket #88",
        "hop_count": 1,
    }
    with closing(db.connect()) as database:
        sessions.add_message(
            database,
            bot["session_id"],
            sessions.Message(
                role="user",
                content="Handle ticket #88.",
                handoff_json=json.dumps(handoff),
            ),
            now=1_797_600_000.0,
        )
    history = rpc.call("session.history", {"session_id": bot["session_id"]})["messages"]
    assert len(history) == 1
    assert history[0]["handoff"] == handoff
    with closing(db.connect()) as database:
        assert teammates.find_by_name(database, "Support Bot") is not None


def test_teammate_run_start_and_finish_broadcast_teammate_changed(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    bot = rpc.call(
        "teammate.create",
        {"request_key": "tm-run-events", "name": "juon"},
    )["teammate"]
    rpc.call("session.resume", {"session_id": bot["session_id"]})
    rpc.received()

    fake_openai.reply(
        ToolCall(
            "SendToUser",
            {"type": "text", "content": "Afternoon is clear.", "end_turn": True},
            call_id="call-juon-1",
        )
    )
    events = rpc.submit(bot["session_id"], "How does my afternoon look?")
    # Drain any trailing profile event emitted right as the turn finishes.
    listed = rpc.call("teammate.list")["teammates"]
    events.extend(rpc.received())

    changed = [
        event["payload"]["teammate_id"] for event in events if event["type"] == "teammate.changed"
    ]
    assert changed.count(bot["id"]) >= 2
    [juon] = [member for member in listed if member["id"] == bot["id"]]
    assert juon["working"] is False
