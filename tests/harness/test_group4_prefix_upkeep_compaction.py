"""Group 4 harness improvements: 1-hour idle prefix refresh, memory upkeep skill boundary, and
compaction dropped-skills filtering."""

import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from atlas.config import Efforts, LanguageModelConfig
from atlas.harness import frozen_prompt, memory_upkeep
from atlas.harness.agent import Agent
from atlas.harness.compression import CompressionPlan, dropped_skills, summary_body
from atlas.harness.compression_text import LEGACY_RELOAD_LOADED, LOADED_SKILLS, RELOAD_LOADED
from atlas.harness.openai_transport import ModelReply
from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.store.sessions import Message, StoredMessage, create_session
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent, task_note

pytestmark = pytest.mark.anyio


def _model(name: str = "gpt-6-luna") -> LanguageModelConfig:
    return LanguageModelConfig(
        model=name,
        effort=Efforts(
            run="high",
            compression_summary="high",
            memory_upkeep="high",
            title="none",
            rolodex="low",
            vision="medium",
        ),
        compress_at_tokens=250_000,
    )


async def _run(agent: Agent, session_id: str, text: str) -> None:
    run = agent.run(session_id, text, trigger="chat", toolset="chat")
    async for _ in run.events:
        pass


async def test_idle_session_refreshes_prefix_after_one_hour_and_notes_superseded_updates(
    isolated_home: Path, fake_openai: FakeOpenAI
) -> None:
    del isolated_home
    t0 = datetime(2026, 10, 9, 9, 0, tzinfo=UTC)
    clock_now = [t0]

    for reply in ("Got it.", "Still warm.", "Refreshed.", "Warm again."):
        fake_openai.reply(reply)

    with closing(connect()) as connection:
        agent = Agent(
            connection,
            fake_openai.client(),
            language_model=_model(),
            clock=lambda: clock_now[0],
            profile="dana",
        )
        await _run(agent, "idle-chat", "Hi Atlas")

        # Update memory after the first turn while under the 1-hour idle threshold.
        MemoryStore().add("memory", "Prefers Metric Units", section="facts")
        clock_now[0] = t0 + timedelta(minutes=30)
        await _run(agent, "idle-chat", "Quick follow-up")

        # Sit idle for over 1 hour (into the next day): prefix should refresh with fresh memory
        # and date, and emit PREFIX_REFRESHED_NOTE once.
        clock_now[0] = t0 + timedelta(hours=25)
        await _run(agent, "idle-chat", "Back after a day")

        # Another quick turn 5 minutes later stays warm and does not repeat the refresh note.
        clock_now[0] = clock_now[0] + timedelta(minutes=5)
        await _run(agent, "idle-chat", "One more question")
        await agent.aclose()

    first, warm, refreshed, warm_after = fake_openai.requests
    assert prompt_sent(warm) == prompt_sent(first)
    assert frozen_prompt.PREFIX_REFRESHED_NOTE not in task_note(warm)

    assert "Prefers Metric Units" not in prompt_sent(first)
    assert "Prefers Metric Units" in prompt_sent(refreshed)
    assert "Saturday, October 10, 2026" in prompt_sent(refreshed)
    assert frozen_prompt.PREFIX_REFRESHED_NOTE in task_note(refreshed)

    assert prompt_sent(warm_after) == prompt_sent(refreshed)
    assert frozen_prompt.PREFIX_REFRESHED_NOTE not in task_note(warm_after)


def test_memory_upkeep_instructions_leave_reusable_procedures_to_skills() -> None:
    assert "Leave reusable procedures and multi-step workflows to skills, not memory" in (
        memory_upkeep.INSTRUCTIONS
    )


def _skill_load_message(msg_id: int, name: str, version: str = "v1") -> StoredMessage:
    return StoredMessage(
        id=msg_id,
        message=Message(
            role="tool",
            content=json.dumps({"name": name, "version": version, "content": f"Body of {name}"}),
            tool_name="Skill",
            tool_call_id=f"call-{msg_id}",
        ),
    )


def test_compaction_dropped_skills_filters_reloaded_tail_and_removed_catalog_skills() -> None:
    previous = StoredMessage(
        id=1,
        message=Message(
            role="user",
            content=(
                f"Earlier work.\n\n{LOADED_SKILLS}legacy-kept, removed-skill{LEGACY_RELOAD_LOADED}"
            ),
            summary=True,
        ),
    )
    compacted = [
        _skill_load_message(2, "pptx"),
        _skill_load_message(3, "slides"),
    ]
    tail = [_skill_load_message(4, "slides")]
    plan = CompressionPlan(previous_summary=previous, compacted=compacted)

    loaded = dropped_skills(
        plan,
        tail=tail,
        available=frozenset({"legacy-kept", "pptx", "slides"}),
    )
    assert loaded == ["legacy-kept", "pptx"]

    body, _ = summary_body(
        "sess-1",
        plan,
        ModelReply(text="## Active task\nBuild deck.", model="gpt-6-luna"),
        tail=tail,
        available=frozenset({"legacy-kept", "pptx", "slides"}),
    )
    assert f"{LOADED_SKILLS}legacy-kept, pptx{RELOAD_LOADED}" in body
    assert "not its text" in body


def test_compaction_dropped_skills_carries_forward_new_reload_suffix() -> None:
    previous = StoredMessage(
        id=1,
        message=Message(
            role="user",
            content=f"Earlier.\n\n{LOADED_SKILLS}pptx{RELOAD_LOADED}",
            summary=True,
        ),
    )
    compacted = [StoredMessage(id=2, message=Message(role="user", content="Continue."))]
    plan = CompressionPlan(previous_summary=previous, compacted=compacted)
    assert dropped_skills(plan, available=frozenset({"pptx"})) == ["pptx"]


def test_idle_stale_false_for_missing_or_fresh_session() -> None:
    t0 = datetime(2026, 10, 9, 9, 0, tzinfo=UTC)
    with closing(connect()) as connection:
        assert not frozen_prompt.idle_stale(connection, "missing", t0)
        create_session(
            connection, "no-prompt", source="chat", model="gpt-6-luna", now=t0.timestamp()
        )
        assert not frozen_prompt.idle_stale(connection, "no-prompt", t0 + timedelta(hours=2))
