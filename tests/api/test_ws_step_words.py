"""Every tool step reaches the app in plain words (`doing` while it runs, `did` once it ran): the
live `tool.start`, a session's stored history and a task's recorded steps; never only the tool's
name."""

import pytest

from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

# Observed through the step events a run without SendToUser streams; a chat's own run never
# sends them (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


REMEMBER = {"action": "write", "section": "Notes", "fact": "Covers the Nordics."}
SEARCH = {"query": "Nordics"}


def _run(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, list[Json]]:
    fake_openai.reply(
        ToolCall("UpdateMemory", REMEMBER, call_id="call-1"),
        ToolCall("SearchPastChats", SEARCH, call_id="call-2"),
    )
    fake_openai.reply("Saved.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Remember that I cover the Nordics")


REMEMBERING = (
    "Remembering “Covers the Nordics.” about you",
    "Remembered “Covers the Nordics.” about you",
)
SEARCHING = ("Searching past conversations", "Searched past conversations")


def test_a_live_step_starts_with_its_words(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    _, events = _run(fake_openai, rpc)

    starts = [e["payload"] for e in events if e["type"] == "tool.start"]
    assert [(start["doing"], start["did"]) for start in starts] == [REMEMBERING, SEARCHING]


def test_a_stored_step_and_a_recorded_task_step_keep_their_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session_id, _ = _run(fake_openai, rpc)

    [_, reply] = rpc.call("session.history", {"session_id": session_id})["messages"]
    steps = [part for part in reply["parts"] if part["kind"] == "tool"]
    assert [(step["doing"], step["did"]) for step in steps] == [REMEMBERING, SEARCHING]
    [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]
    assert [(step["doing"], step["did"]) for step in task["steps"]] == [REMEMBERING, SEARCHING]


def test_a_result_written_for_the_model_is_never_shown_beside_its_step(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # GetDynamicTools answers with tools' names and schemas: words for the model.
    fake_openai.reply(ToolCall("GetDynamicTools", {"pattern": "rolodex"}, call_id="call-1"))
    fake_openai.reply("Found it.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Find the Rolodex tools")

    [done] = [e["payload"] for e in events if e["type"] == "tool.complete"]
    assert done["summary"] == ""
    [_, reply] = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert [part["summary"] for part in reply["parts"] if part["kind"] == "tool"] == [""]
    [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]
    assert [step["summary"] for step in task["steps"]] == [""]


def test_a_step_speaks_to_the_rep_while_the_model_still_reads_its_own_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    # Nothing is connected: the calendar tool tells the model to "Ask the user to connect …".
    fake_openai.reply(ToolCall("ListCalendarEvents", {}, call_id="call-1"))
    fake_openai.reply("Connect a calendar first.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "What's on my calendar today?")

    shown = "No calendar is connected. Connect Google or Microsoft on the Connectors page."
    [done] = [e["payload"] for e in events if e["type"] == "tool.complete"]
    assert done["summary"] == shown
    [_, reply] = rpc.call("session.history", {"session_id": session_id})["messages"]
    assert [part["summary"] for part in reply["parts"] if part["kind"] == "tool"] == [shown]
    [task] = rpc.call("task.list", {"session_id": session_id})["tasks"]
    assert [step["summary"] for step in task["steps"]] == [shown]
    [result] = [
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("type") == "function_call_output"
    ]
    assert "Ask the user to connect Google or Microsoft" in result
