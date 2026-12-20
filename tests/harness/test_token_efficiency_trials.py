"""Tests for token-efficiency flags under `config.TOKEN_TRIALS`."""

import json
from pathlib import Path

from atlas import config
from atlas.harness import claude_history, codex_turns
from atlas.tools import discovery, instruction_parts
from atlas.tools.registry import definitions


def _enable_trials(home: Path, *names: str) -> None:
    lines = ["token_trials:"] + [f"  {name}: on" for name in names]
    (home / "config.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_parallel_subscription_tools_flag_controls_opening(isolated_home: Path) -> None:
    items = [{"type": "message", "role": "user", "content": "Check mail and calendar"}]
    default_claude = claude_history.first_message(items)
    default_codex = codex_turns._opening()
    assert "Call one tool at a time." in str(default_claude[0])
    assert "Call one tool at a time." in default_codex

    _enable_trials(isolated_home, "parallel_subscription_tools")
    flagged_claude = claude_history.first_message(items)
    flagged_codex = codex_turns._opening()
    assert "Call one tool at a time." not in str(flagged_claude[0])
    assert "Call one tool at a time." not in flagged_codex
    assert "in parallel" in str(flagged_claude[0])
    assert "in parallel" in flagged_codex


def test_compact_skills_catalog_drops_site_guides_and_shrinks_prompt(isolated_home: Path) -> None:
    tool_names = frozenset({"Skill", "OpenUrl", "Read", "SendToUser"})
    default_block = instruction_parts.agent_skills_block(tool_names, model="deepseek-flash")
    default_coord = instruction_parts.skill_catalog_prompt(tool_names, model="deepseek-flash")

    _enable_trials(isolated_home, "compact_skills_catalog")
    compact_block = instruction_parts.agent_skills_block(tool_names, model="deepseek-flash")
    compact_coord = instruction_parts.skill_catalog_prompt(tool_names, model="deepseek-flash")

    assert "site-marriott" not in compact_block
    assert "site-marriott" not in compact_coord
    assert len(compact_block) < len(default_block)
    assert len(compact_coord) < len(default_coord)


def test_lean_eager_tools_offloads_low_frequency_tools_and_shell_without_cloud_computer(
    isolated_home: Path,
) -> None:
    assert not config.has_cloud_computer()
    default_chat = discovery.defined("chat") - discovery.withheld_without_cloud_computer("chat")
    assert "Shell" in default_chat
    assert "SearchHackerNews" in default_chat
    assert "UpdateRoutine" in default_chat

    default_schemas = [t for t in definitions("chat") if t["name"] in default_chat]
    default_bytes = len(json.dumps(default_schemas))

    _enable_trials(isolated_home, "lean_eager_tools")
    lean_chat = discovery.defined("chat") - discovery.withheld_without_cloud_computer("chat")
    assert "Shell" not in lean_chat
    assert "SearchHackerNews" not in lean_chat
    assert "UpdateRoutine" not in lean_chat
    assert "SendToUser" in lean_chat
    assert "Read" in lean_chat
    assert "Skill" in lean_chat
    assert "Task" in lean_chat

    lean_schemas = [t for t in definitions("chat") if t["name"] in lean_chat]
    lean_bytes = len(json.dumps(lean_schemas))
    assert lean_bytes < default_bytes * 0.55
