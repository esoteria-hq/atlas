"""Prompt coverage for Atlas inline OpenUI visual guidance in Teammate and Direct Chats."""

from __future__ import annotations

from datetime import UTC, datetime

from atlas.harness import chat_instructions
from atlas.store.run_kind import kind_of
from atlas.tools import discovery

_STARTED = datetime(2026, 12, 28, 17, 0, tzinfo=UTC)


def _prompt_for(kind_name: str) -> str:
    kind = kind_of(kind_name)
    names = discovery.CHAT_ALWAYS_SENT if kind.name == "chat" else discovery.DIRECT_CHAT_ALWAYS_SENT
    return chat_instructions.build(
        names,
        model="gpt-6-sol",
        started_at=_STARTED,
        zone=None,
        memory=(),
        rolodex_index="",
        task_folder=None,
        cloud_computer=False,
        connected=(),
        facts=chat_instructions.ChatFacts(),
        kind=kind,
    )


def test_teammate_and_direct_chat_prompts_include_inline_openui_visual_guidance() -> None:
    for kind_name in ("chat", "direct_chat"):
        prompt = _prompt_for(kind_name)
        assert "## Files and visuals" in prompt
        assert "```openui" in prompt
        assert "root = Card([...])" in prompt
        assert "LineChart" in prompt
        assert "BarChart" in prompt
        assert "Tabs([Tab(label, children)])" in prompt
        assert "GetWeather" in prompt
