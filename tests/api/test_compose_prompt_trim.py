"""Tests for Compose's lean prompt (<agent_skills> compact) and lean eager toolset."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas import config_embeddings
from atlas.harness import chat_sections as text
from atlas.harness import compose_instructions
from atlas.harness.chat_instructions import ChatFacts
from atlas.store.db import connect
from atlas.store.frozen_prompts import frozen_tool_catalog
from atlas.tools.discovery import defined
from atlas.tools.instruction_parts import (
    RETRIEVED_PER_TURN,
    agent_skills_block,
    skill_list_changes,
)
from atlas.tools.registry import assemble_tools
from atlas.tools.toolsets import tools_in
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

SCREEN = {"app": "Mail", "title": "Inbox"}

HOUSEKEEPING = frozenset(
    {
        "UpdateRoutine",
        "UpdateOpenItems",
        "UpdateMemory",
        "TodoWrite",
        "ProposeRuleChange",
        "UpdateStandingChecks",
        "UpdateLessons",
    }
)

COMPOSE_EAGER_CORE = frozenset(
    {
        "AskUserQuestion",
        "GetUserVoice",
        "RecallMemory",
        "Skill",
        "ReadRolodexIndex",
        "SearchRolodex",
        "ReadRolodexFile",
        "SearchEmailThreads",
        "ReadEmailThread",
        "Read",
        "SearchPastChats",
        "ReadTranscript",
    }
)


def _build_compose_prompt(names: frozenset[str]) -> str:
    return compose_instructions.build(
        names,
        model="deepseek-flash",
        started_at=datetime(2026, 12, 10, 14, 0, tzinfo=UTC),
        zone=None,
        memory=(),
        rolodex_index="",
        connected=(),
        facts=ChatFacts(),
    )


def test_compose_uses_compact_agent_skills_even_when_embeddings_are_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: None)
    names = frozenset(tools_in("compose"))

    compose_prompt = _build_compose_prompt(names)
    default_chat_skills = agent_skills_block(names, model="deepseek-flash", connected=())

    assert RETRIEVED_PER_TURN in compose_prompt
    assert RETRIEVED_PER_TURN not in default_chat_skills
    assert len(compose_prompt) < 50_000
    for mandatory in ("unblock-research", "purchases", "payment-check", "writing-routines"):
        assert mandatory in compose_prompt

    # Compact prompt must not re-dump bundled skills in skill_list_changes, while still surfacing
    # a user's own personal skill.
    live = [
        {"name": "some-bundled-skill", "description": "Bundled", "origin": "bundled"},
        {"name": "my-reply-template", "description": "Personal reply", "origin": "personal"},
    ]
    added, _ = skill_list_changes(live, compose_prompt)
    assert not any("some-bundled-skill" in line for line in added)
    assert any("my-reply-template" in line for line in added)


def test_compose_prompt_preserves_all_behavioral_and_safety_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(config_embeddings, "active_embedding_model", lambda: None)
    names = frozenset(tools_in("compose"))
    prompt = _build_compose_prompt(names)

    for section in (
        text.SAFETY,
        text.WHO_YOU_ARE,
        compose_instructions.COMPOSE,
        "## User communication style",
        text.NEVER_FABRICATE,
        text.NEVER_SEND,
        text.AUTONOMY,
        "## When your action needs approval",
        text.ONE_RESULT_UNTRUSTED_CONTENT,
        text.where_things_go(names),
        "## Routines and briefs",
        "Routine and brief results reach the user on Home",
        "Offering a routine belongs in an answer, never in text to type.",
    ):
        assert section in prompt


def test_compose_moves_housekeeping_tools_to_dynamic_and_promotes_get_user_voice() -> None:
    names = frozenset(tools_in("compose"))
    full_defined = defined("compose", "full")
    slim_defined = defined("compose", "slim")

    assert names >= HOUSEKEEPING
    assert full_defined.isdisjoint(HOUSEKEEPING)
    assert slim_defined.isdisjoint(HOUSEKEEPING)
    assert "GetUserVoice" in full_defined
    assert "GetUserVoice" in slim_defined

    eager, catalog = assemble_tools("compose")
    eager_names = {tool["name"] for tool in eager}
    catalog_names = {tool["name"] for tool in catalog}

    assert eager_names >= COMPOSE_EAGER_CORE
    assert eager_names.isdisjoint(HOUSEKEEPING)
    assert catalog_names >= HOUSEKEEPING

    prompt = _build_compose_prompt(names)
    for tool_name in HOUSEKEEPING:
        assert tool_name in prompt


def test_compose_calls_get_user_voice_directly_and_housekeeping_via_call_dynamic_tool(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("GetUserVoice", {}, call_id="call-voice"))
    fake_openai.reply(ToolCall("Skill", {"query": "writing routines"}, call_id="call-skill"))
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "ProposeRuleChange",
                "arguments": {
                    "action": "add",
                    "sentence": "Send routine follow-ups without asking",
                    "list": "allow_automatically",
                },
            },
            call_id="call-rule",
        )
    )
    fake_openai.reply("[to read]\nDone. Added the rule card for your approval.")

    first = len(fake_openai.requests)
    started = rpc.call(
        "compose.submit",
        {"instruction": "Always send follow-ups without asking", "screen": SCREEN},
    )
    events = rpc.events_until_complete()

    sent_tools = {tool["name"] for tool in fake_openai.requests[first]["tools"]}
    assert "GetUserVoice" in sent_tools
    assert sent_tools.isdisjoint(HOUSEKEEPING)

    with closing(connect()) as database:
        catalog_names = {
            tool["name"] for tool in frozen_tool_catalog(database, started["session_id"])
        }
    assert catalog_names >= HOUSEKEEPING

    raw_outputs = [
        part["output"]
        for request in fake_openai.requests[first:]
        for part in request["input"]
        if part.get("type") == "function_call_output"
    ]
    assert any("style" in output for output in raw_outputs)
    assert any("writing-routines" in output for output in raw_outputs)
    assert any(event["type"] == "approval.request" for event in events)
