"""Empty filtered searches emit engine-owned atlas_news widening reminders outside untrusted
tool payloads, and executor subagents are told to broaden searches and check connected apps."""

import json

from atlas.harness import search_reminders
from atlas.store.sessions import DisplayMetadata, Message, ToolCall


def _step(
    tool: str, arguments: dict[str, object], output: dict[str, object], *, ok: bool = True
) -> list[Message]:
    return [
        Message(
            role="assistant",
            content="",
            tool_calls=[ToolCall(call_id="call-1", name=tool, arguments=json.dumps(arguments))],
        ),
        Message(
            role="tool",
            content=json.dumps(output),
            tool_call_id="call-1",
            tool_name=tool,
            display_metadata=DisplayMetadata(ok=ok),
        ),
    ]


def test_empty_filtered_email_search_produces_engine_reminder() -> None:
    history = _step("SearchEmailThreads", {"words": "PTO Q2 accrual"}, {"threads": []})

    notes = search_reminders.reminders_for_step(history)

    assert len(notes) == 1
    assert "SearchEmailThreads" in notes[0]
    assert "no filters" in notes[0]


def test_empty_unfiltered_email_search_produces_no_reminder() -> None:
    history = _step("SearchEmailThreads", {"max_results": 25}, {"threads": []})

    assert search_reminders.reminders_for_step(history) == []


def test_nonempty_email_search_produces_no_reminder() -> None:
    history = _step("SearchEmailThreads", {"words": "PTO"}, {"threads": [{"thread_id": "t1"}]})

    assert search_reminders.reminders_for_step(history) == []


def test_empty_slack_search_through_call_dynamic_tool_produces_engine_reminder() -> None:
    history = _step(
        "CallDynamicTool",
        {"namespace": "slack", "toolName": "SearchSlack", "arguments": {"words": "PTO"}},
        {"messages": []},
    )

    notes = search_reminders.reminders_for_step(history)

    assert len(notes) == 1
    assert "FindSlackPeopleAndChannels" in notes[0]
    assert "ReadSlackConversation" in notes[0]


def test_empty_filtered_files_search_produces_engine_reminder() -> None:
    history = _step("SearchConnectedFiles", {"name": "Budget"}, {"files": []})

    notes = search_reminders.reminders_for_step(history)

    assert len(notes) == 1
    assert "SearchConnectedFiles" in notes[0]
    assert "ReadConnectedFile" in notes[0]
