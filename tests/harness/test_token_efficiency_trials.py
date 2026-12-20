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


def test_compact_tool_results_compacts_envelope_line_numbers_and_write_diff(
    isolated_home: Path, tmp_path: Path
) -> None:
    from atlas.source_evidence import tool_result
    from atlas.tools import code_local_exec, code_tools, line_pages

    default_env = tool_result(
        '{"ok": true, "items": [1, 2, 3]}',
        tool="Read",
        call_id="call_1",
        from_others=False,
    )
    default_read = line_pages.numbered("a.txt", 1, [f"line {i}" for i in range(1, 26)], 25)
    default_write = code_local_exec.write_file(tmp_path, "one.txt", content="a\nb\nc\n")

    _enable_trials(isolated_home, "compact_tool_results")
    compact_env = tool_result(
        '{"ok": true, "items": [1, 2, 3]}',
        tool="Read",
        call_id="call_1",
        from_others=False,
    )
    compact_read = line_pages.numbered("a.txt", 1, [f"line {i}" for i in range(1, 26)], 25)
    compact_write = code_local_exec.write_file(tmp_path, "two.txt", content="a\nb\nc\n")
    diag_res = code_tools._with_diagnostics_summary(
        {
            "path": "two.py",
            "diagnostics": [
                {"severity": "error", "line": 1, "column": 1, "message": "Syntax error"}
            ],
        }
    )

    assert len(compact_env) < len(default_env)
    assert '"references"' not in compact_env
    assert ", " not in compact_env
    assert len(str(compact_read["content"])) < len(str(default_read["content"]))
    lines = str(compact_read["content"]).splitlines()
    assert lines[0].startswith("1|")
    assert lines[1].startswith("|")
    assert lines[9].startswith("10|")
    assert lines[24].startswith("25|")
    assert default_write["diff"] != ""
    assert compact_write["diff"] == ""
    assert compact_write["added"] == 3
    assert "diagnostics_summary" in diag_res
    assert "diagnostics" not in diag_res


def test_compact_system_prompt_moves_volatile_user_and_time_after_cache_boundary(
    isolated_home: Path,
) -> None:
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    from atlas.harness import chat_instructions, session_context
    from atlas.tools.registry import RunKind

    facts = chat_instructions.ChatFacts(
        user_name="Vivek",
        user_addresses=("vivek@esoteria.ai",),
    )
    kind = RunKind("chat", "chat", users_chat=True, talks_through_send_to_user=True)
    names = frozenset({"SendToUser", "Read", "Skill"})
    started = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    zone = ZoneInfo("Asia/Kolkata")

    default_full = chat_instructions.build(
        names,
        model="deepseek-flash",
        started_at=started,
        zone=zone,
        memory=(),
        rolodex_index="",
        task_folder=None,
        cloud_computer=False,
        connected=(),
        facts=facts,
        kind=kind,
    )
    default_prefix, _ = session_context.split(default_full)

    _enable_trials(isolated_home, "compact_system_prompt")
    compact_full = chat_instructions.build(
        names,
        model="deepseek-flash",
        started_at=started,
        zone=zone,
        memory=(),
        rolodex_index="",
        task_folder=None,
        cloud_computer=False,
        connected=(),
        facts=facts,
        kind=kind,
    )
    compact_prefix, compact_ctx = session_context.split(compact_full)

    assert "Vivek" in default_prefix
    assert "Asia/Kolkata" in default_prefix
    assert "Vivek" not in compact_prefix
    assert "Asia/Kolkata" not in compact_prefix
    assert "Vivek" in compact_ctx
    assert "Asia/Kolkata" in compact_ctx
    assert len(compact_prefix) < len(default_prefix) - 2_000
