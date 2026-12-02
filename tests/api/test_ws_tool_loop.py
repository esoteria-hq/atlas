"""The tool loop over /ws: Atlas calls tools and reports each step; failures and the budget."""

import json
import shutil
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from atlas.harness.budget import GRACE_REQUEST
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message
from atlas.store.sessions import ToolCall as StoredCall
from atlas.store.usage import model_calls
from tests.api.memory_calls import entries_on_disk
from tests.api.offered import offered_in_chat
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import (
    FakeOpenAI,
    Reasoning,
    ToolCall,
    Usage,
    conversation,
    prompt_sent,
    task_note,
)

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


# The tests' clock (tests/api/conftest.py), which stamps each tool step.
STEP_AT = datetime(2026, 10, 9, 15, 0, tzinfo=UTC).timestamp()


def available() -> str:
    """What a run in chat is told it may call instead of a tool it wasn't offered."""
    return ", ".join(sorted(offered_in_chat()))


def test_atlas_calls_a_tool_reports_each_step_then_answers(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    remember = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
    fake_openai.reply(Reasoning("enc-1"), ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Remember that I cover the Nordics")

    assert [(event["seq"], event["type"], event["payload"]) for event in events[:-1]] == [
        (
            1,
            "tool.start",
            {
                "tool_call_id": "call-1",
                "name": "UpdateMemory",
                "arguments": remember,
                "doing": "Remembering “Covers the Nordics.” about you",
                "did": "Remembered “Covers the Nordics.” about you",
                "at": STEP_AT,
            },
        ),
        (
            2,
            "tool.complete",
            {
                "tool_call_id": "call-1",
                "name": "UpdateMemory",
                "ok": True,
                "summary": "Entry added.",
                "at": STEP_AT,
                "info_cards": [],
            },
        ),
        (3, "message.delta", {"text": "Saved."}),
    ]
    assert events[-1]["payload"]["status"] == "complete"
    assert events[-1]["payload"]["text"] == "Saved."
    assert entries_on_disk(isolated_home, "USER.md") == ["Covers the Nordics."]


def test_the_tool_call_and_its_result_go_back_to_the_model_after_its_reasoning(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {"action": "write", "section": "Facts", "fact": "Acme renews in March."}
    fake_openai.reply(Reasoning("enc-1"), ToolCall("UpdateMemory", remember, call_id="call-1"))
    fake_openai.reply("Saved.")
    session_id = rpc.call("session.create")["session_id"]

    rpc.submit(session_id, "Remember Acme renews in March")

    first, second = fake_openai.requests
    assert [tool["name"] for tool in first["tools"]] == offered_in_chat()
    assert second["tools"] == first["tools"]
    assert (
        prompt_sent(second).split("\n\n[CURRENT TASK]")[0]
        == prompt_sent(first).split("\n\n[CURRENT TASK]")[0]
    )
    sent = conversation(second)
    assert [item.get("type") for item in sent] == [
        "message",
        "reasoning",
        "function_call",
        "function_call_output",
    ]
    assert sent[2] == {
        "type": "function_call",
        "call_id": "call-1",
        "name": "UpdateMemory",
        "arguments": json.dumps(remember),
    }
    assert sent[3]["call_id"] == "call-1"
    assert _output(sent[3])["message"] == "Entry added."


def _output(item: dict[str, Any]) -> dict[str, Any]:
    return json.loads(item["output"])


def test_failed_calls_come_back_to_the_model_as_error_results_and_the_run_goes_on(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    # A file where the memories folder belongs makes the memory tool itself raise.
    shutil.rmtree(isolated_home / "memories", ignore_errors=True)
    (isolated_home / "memories").write_text("not a folder")
    fake_openai.reply(
        ToolCall("crm_lookup", {"company": "Acme"}, call_id="call-unknown"),
        ToolCall("UpdateMemory", '{"action": "add", "target": ', call_id="call-bad-json"),
        ToolCall("UpdateMemory", '["add"]', call_id="call-not-object"),
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Facts", "fact": "x"},
            call_id="call-raises",
        ),
    )
    fake_openai.reply("I couldn't save that.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "Look up Acme and remember it")

    completes = [event["payload"] for event in events if event["type"] == "tool.complete"]
    assert [(done["tool_call_id"], done["ok"]) for done in completes] == [
        ("call-unknown", False),
        ("call-bad-json", False),
        ("call-not-object", False),
        ("call-raises", False),
    ]
    starts = [event["payload"] for event in events if event["type"] == "tool.start"]
    assert [start["arguments"] for start in starts[1:3]] == [{}, {}]
    outputs = {
        item["call_id"]: _output(item)
        for item in conversation(fake_openai.requests[1])
        if item.get("type") == "function_call_output"
    }
    assert outputs["call-unknown"] == {
        "error": f"Tool 'crm_lookup' does not exist. Available tools: {available()}"
    }
    invalid = {
        "error": "Invalid tool arguments",
        "message": "Tool arguments must be a valid JSON object; tool was not executed.",
    }
    assert outputs["call-bad-json"] == invalid
    assert outputs["call-not-object"] == invalid
    assert outputs["call-raises"]["error"].startswith("Tool execution failed: ")
    # The error names tools, words for the model: the step shows the rep none of it.
    assert completes[0]["summary"] == ""
    assert events[-1]["payload"]["status"] == "complete"
    assert events[-1]["payload"]["text"] == "I couldn't save that."


def test_parallel_calls_each_get_exactly_one_result_in_call_order(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    fake_openai.reply(
        "Saving both.",
        ToolCall(
            "UpdateMemory",
            {"action": "write", "section": "Name", "fact": "Name: Dana.", "users_word": "I'm Dana"},
        ),
        ToolCall(
            "UpdateMemory", {"action": "write", "section": "Facts", "fact": "Sells Atlas Cloud."}
        ),
    )
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "I'm Dana and we sell Atlas Cloud")

    assert [event["type"] for event in events] == [
        "message.delta",
        "tool.start",
        "tool.complete",
        "tool.start",
        "tool.complete",
        "message.delta",
        "message.complete",
    ]
    sent = conversation(fake_openai.requests[1])
    calls = [item["call_id"] for item in sent if item.get("type") == "function_call"]
    results = [item["call_id"] for item in sent if item.get("type") == "function_call_output"]
    assert results == calls and len(calls) == 2
    assert [item.get("type") for item in sent[1:]] == [
        "message",
        "function_call",
        "function_call",
        "function_call_output",
        "function_call_output",
    ]
    assert entries_on_disk(isolated_home, "USER.md") == ["Name: Dana."]
    assert entries_on_disk(isolated_home, "MEMORY.md") == ["Sells Atlas Cloud."]


def test_message_complete_totals_every_model_call_of_the_run(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    remember = {
        "action": "write",
        "section": "Name",
        "fact": "Name: Dana.",
        "users_word": "I'm Dana",
    }
    fake_openai.reply(
        ToolCall("UpdateMemory", remember), usage=Usage(input_tokens=1_000, output_tokens=50)
    )
    fake_openai.reply(
        "Saved.", usage=Usage(input_tokens=2_000, cached_tokens=1_000, output_tokens=30)
    )
    session_id = rpc.call("session.create")["session_id"]

    events = rpc.submit(session_id, "I'm Dana")

    # 1,000 × $0.10/M + 50 × $0.50/M = $0.000125; then 1,000 uncached × $0.10/M + 1,000 cached
    # × $0.01/M + 30 × $0.50/M = $0.000125. The run: $0.00025.
    assert events[-1]["payload"]["usage"] == {
        "input_tokens": 2_000,
        "cached_tokens": 1_000,
        "cache_write_tokens": 0,
        "output_tokens": 80,
        "reasoning_tokens": 0,
        "cost_usd": pytest.approx(0.00025),
    }
    with closing(connect()) as db:
        assert [call.task for call in model_calls(db, session_id)] == ["run", "run"]


def test_the_internal_checkpoint_has_no_tools_and_rejects_an_unexpected_call(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    (isolated_home / "config.yaml").write_text("execution:\n  iterations: 1\n")
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Acme"}))
    fake_openai.reply("Progress", ToolCall("UpdateMemory", {"action": "add"}, call_id="late"))
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Find everything on Acme")
    task = rpc.call("task.list", {"session_id": session_id})["tasks"][0]
    assert (task["status"], task["wait_reason"]) == ("waiting", "checkpoint")
    assert fake_openai.requests[1]["tools"] == fake_openai.requests[0]["tools"]
    assert fake_openai.requests[1]["tool_choice"] == "none"
    assert task_note(fake_openai.requests[1]).endswith(GRACE_REQUEST)
    assert len([event for event in events if event["type"] == "tool.complete"]) == 1
    assert events[-1]["payload"]["status"] == "error"
    assert events[-1]["payload"]["text"] == ""
    history = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert GRACE_REQUEST not in json.dumps(history)
    assert "Progress" not in json.dumps(history)
    assert "late" not in json.dumps(history)


def test_a_call_a_crash_left_without_a_result_is_answered_before_the_next_request(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Hello")
    fake_openai.reply("Yes.")
    session_id = rpc.call("session.create")["session_id"]
    rpc.submit(session_id, "Hi")
    # The engine stopped after saving a call and before saving its result; a stray result too.
    with closing(connect()) as db:
        lost = StoredCall("call-lost", "memory", '{"action": "add"}')
        add_message(db, session_id, Message("assistant", "", tool_calls=[lost]), now=1.0)
        stray = Message("tool", '{"ok": true}', tool_call_id="call-nobody-made", tool_name="memory")
        add_message(db, session_id, stray, now=1.0)

    rpc.submit(session_id, "Still there?")

    sent = conversation(fake_openai.requests[1])
    assert [(item.get("type"), item.get("call_id")) for item in sent[2:]] == [
        ("function_call", "call-lost"),
        ("function_call_output", "call-lost"),
        ("message", None),
    ]
    assert _output(sent[3]) == {
        "error": "No result: the run stopped before this tool call finished."
    }
