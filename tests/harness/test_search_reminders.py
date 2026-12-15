"""Empty filtered searches emit engine-owned atlas_news widening reminders outside untrusted
tool payloads, and executor subagents are told to broaden searches and check connected apps."""

import json
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from atlas.harness import search_reminders
from atlas.harness.prompt import build_system_prompt
from atlas.store.sessions import DisplayMetadata, Message, ToolCall
from atlas.tools.registry import subagent_manifest
from atlas.tools.subagent_types import SubagentType
from tests.harness.run_kinds import kind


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


def test_executor_prompt_instructs_broadening_searches_and_checking_connected_apps() -> None:
    prompt = build_system_prompt(
        kind=kind("child", "executor", subagent=True),
        trigger="job",
        model="deepseek-flash",
        started_at=datetime(2026, 11, 4, 9, 30, tzinfo=UTC),
        zone=ZoneInfo("UTC"),
        tool_names={*subagent_manifest("executor").gives, "GetDynamicTools", "CallDynamicTool"},
        instructions="Reconcile PTO balances.",
    )

    assert "connected_now" in prompt
    assert "broaden" in prompt.lower()
    assert "empty keyword search" in prompt.lower()


@pytest.mark.parametrize("subagent_type", ["executor", "clone"])
def test_executor_and_clone_proceed_with_closest_real_fields_rather_than_stalling(
    subagent_type: SubagentType,
) -> None:
    prompt = build_system_prompt(
        kind=kind("child", subagent_type, subagent=True),
        trigger="job",
        model="deepseek-flash",
        started_at=datetime(2026, 11, 4, 9, 30, tzinfo=UTC),
        zone=ZoneInfo("UTC"),
        tool_names={
            *subagent_manifest(subagent_type).gives,
            "GetDynamicTools",
            "CallDynamicTool",
        },
        instructions="Update CRM records.",
    )

    assert "make an educated guess rather than stalling." in prompt
    assert (
        "When real connected records lack an optional or differently-named field, proceed using "
        "the closest real fields present and note any caveat in your final report rather than "
        "stopping with no action." in prompt
    )
