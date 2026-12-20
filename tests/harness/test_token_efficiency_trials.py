"""Tests for default token-efficiency behavior across prompts, skills, tools, and results."""

from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from atlas import config
from atlas.harness import (
    chat_instructions,
    chat_sections,
    claude_history,
    codex_wire,
    session_context,
)
from atlas.source_evidence import FROM_OTHERS, tool_result
from atlas.tools import code_local_exec, discovery, instruction_parts, line_pages
from atlas.tools.registry import RunKind


def test_subscription_openings_encourage_parallel_reads_by_default() -> None:
    items = [{"type": "message", "role": "user", "content": "Check mail and calendar"}]
    claude_opening = claude_history.first_message(items)
    codex_opening = codex_wire.opening()
    assert "Call one tool at a time." not in str(claude_opening[0])
    assert "Call one tool at a time." not in codex_opening
    assert "in parallel" in str(claude_opening[0])
    assert "in parallel" in codex_opening


def test_skills_catalog_drops_site_guides_by_default(isolated_home: Path) -> None:
    del isolated_home
    tool_names = frozenset({"Skill", "OpenUrl", "Read", "SendToUser"})
    block = instruction_parts.agent_skills_block(tool_names, model="deepseek-flash")
    coord = instruction_parts.skill_catalog_prompt(tool_names, model="deepseek-flash")

    assert "site-marriott" not in block
    assert "site-marriott" not in coord


def test_eager_tools_keep_prompt_referenced_tools_and_offload_unused_tools(
    isolated_home: Path,
) -> None:
    del isolated_home
    assert not config.has_cloud_computer()
    eager_chat = discovery.defined("chat") - discovery.withheld_without_cloud_computer("chat")

    # Prompt-referenced tools stay eager (matching Grok Bot PR #166).
    for kept in (
        "SendToUser",
        "ReactToMessage",
        "DraftExternalMessage",
        "RecallMemory",
        "UpdateMemory",
        "UpdateRoutine",
        "Read",
        "Skill",
        "Task",
    ):
        assert kept in eager_chat, kept

    # News tools, UpdateOpenItems, and cloud-computer-only Shell/Screenshot are offloaded.
    for offloaded in (
        "Shell",
        "Screenshot",
        "UpdateOpenItems",
        "SearchHackerNews",
        "ListHackerNewsStories",
        "SearchReddit",
        "ListSubredditPosts",
        "ReadFeed",
    ):
        assert offloaded not in eager_chat, offloaded


def test_tool_results_are_compact_by_default_while_preserving_security_markers(
    isolated_home: Path, tmp_path: Path
) -> None:
    del isolated_home
    own_env = tool_result(
        '{"ok": true, "items": [1, 2, 3]}',
        tool="Read",
        call_id="call_1",
        from_others=False,
    )
    untrusted_env = tool_result(
        '{"subject": "Hi"}',
        tool="ReadEmailThread",
        call_id="call_2",
        from_others=True,
    )
    read_out = line_pages.numbered("a.txt", 1, [f"line {i}" for i in range(1, 26)], 25)
    write_new = code_local_exec.write_file(tmp_path, "new.txt", content="a\nb\nc\n")
    write_edit = code_local_exec.write_file(tmp_path, "new.txt", content="a\nB\nc\n")

    assert '"authority":"evidence"' in own_env
    assert '"references"' not in own_env
    assert ", " not in own_env
    assert f'"untrusted":"{FROM_OTHERS}"' in untrusted_env

    lines = str(read_out["content"]).splitlines()
    assert lines[0].startswith("1|")
    assert lines[1].startswith("|")
    assert lines[9].startswith("10|")
    assert lines[24].startswith("25|")

    assert write_new["diff"] == ""
    assert write_new["added"] == 3
    assert write_edit["diff"] != ""


def test_chat_prompt_keeps_behavior_sections_verbatim_and_moves_volatile_context_past_boundary(
    isolated_home: Path,
) -> None:
    del isolated_home
    facts = chat_instructions.ChatFacts(
        user_name="Vivek",
        user_addresses=("vivek@esoteria.ai",),
    )
    kind = RunKind("chat", "chat", users_chat=True, talks_through_send_to_user=True)
    names = frozenset({"SendToUser", "Read", "Skill"})
    started = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
    zone = ZoneInfo("Asia/Kolkata")

    full = chat_instructions.build(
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
    prefix, ctx = session_context.split(full)

    # Volatile per-user and timezone info stays after the cache boundary.
    assert "Vivek" not in prefix
    assert "Asia/Kolkata" not in prefix
    assert "Vivek" in ctx
    assert "Asia/Kolkata" in ctx

    # Core behavioral sections remain verbatim.
    assert chat_sections.HOW_A_TURN_WORKS in prefix
    assert chat_sections.USER_COMMUNICATION_STYLE in prefix
    assert chat_sections.ASKING_FOR_DECISIONS in prefix
    assert chat_sections.NEVER_FABRICATE in prefix
