"""The delegation rules are written once (`delegating_prompt`) and read by every prompt that
delegates, each line given only with the tools it names."""

import base64
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from atlas.harness import delegating_prompt
from atlas.harness.prompt import build_system_prompt
from atlas.tools.registry import capability_names, kind_tools
from atlas.tools.toolsets import tools_in
from tests.api.cloud_computers import name_cloud_computer
from tests.harness.run_kinds import built, kind

STARTED = datetime(2026, 11, 4, 9, 30, tzinfo=UTC)
DELEGATION_RULE = (
    "Rule of thumb: if an ask would take more than two rounds of tool calls, it must go to an "
    "executor"
)


def _chat() -> str:
    tools, catalog = kind_tools(kind("chat"))
    return build_system_prompt(
        kind=kind("chat"),
        trigger="chat",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/Berlin"),
        tool_names=capability_names(tools, catalog),
    )


def _routine_run() -> str:
    return build_system_prompt(
        kind=kind("routine", "routineRun"),
        trigger="job",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/Berlin"),
        tool_names={*tools_in("routine"), "GetDynamicTools", "CallDynamicTool"},
        instructions="Every weekday, check the news about Acme.",
    )


def _section(text: str, heading: str) -> str:
    begin = text.index(heading)
    end = text.find("\n#", begin + len(heading))
    return text[begin : end if end != -1 else None]


def test_the_chat_and_a_background_run_share_one_threshold_and_one_set_of_limits() -> None:
    chat = _section(_chat(), "## Delegating and multitasking")
    routine = _section(_routine_run(), "# Delegating and multitasking")

    for each in (chat, routine):
        assert DELEGATION_RULE in each
        assert "three or more accounts" not in each
        assert "and cannot send, spend or ask the user" in each
        assert "propose it with the tool that sends it" in each


def test_a_run_nobody_is_in_is_never_told_to_tell_the_user() -> None:
    routine = _section(_routine_run(), "# Delegating and multitasking")

    assert "tell the user plainly" not in routine
    assert "every message from the user" not in routine
    assert "Starting on it" not in routine
    assert "Reconcile the list on every finished Subagent" in routine


def test_the_chat_stops_its_helpers_through_the_tools_it_has() -> None:
    chat = _section(_chat(), "## Delegating and multitasking")

    assert "StopSubagent with all: true (looked up in the atlas namespace first" in chat
    assert "AwaitShell" not in chat


def test_videos_go_to_a_helper_through_tasks_file_attachments() -> None:
    main = built(
        "discussion", trigger="job", surface="chat", model="deepseek-flash", started_at=STARTED
    )

    assert "in attachments" not in main
    assert "through Task file_attachments" in main or "Atlas has no video model yet" in main


def test_a_blocked_helper_is_reported_never_redone() -> None:
    chat = _section(_chat(), "## Delegating and multitasking")
    routine = _section(_routine_run(), "# Delegating and multitasking")

    assert "When a Subagent reports it was blocked or failed, that is the answer" in chat
    assert "Don't redo the steps it tried or route around the block yourself" in chat
    assert "resume that Subagent with the same prompt" in chat
    assert "in your result rather than redoing its work" in routine


def test_the_chat_hands_the_user_the_screen_once_its_helper_reports_a_human_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A helper stopped at a human step is the cue to hand the user the screen
    (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md)."""
    name_cloud_computer()
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    chat = _section(_chat(), "## Delegating and multitasking")
    routine = _section(_routine_run(), "# Delegating and multitasking")

    said = [
        "then end your turn.",
        "The exception is a computerUse Subagent stopped at a step only the user can do",
        "that's your cue to follow up or hand the user the screen",
        "saved logins first (FillVaultLogin), then any connected password manager, and only then "
        "the Secure Form or handing over the screen",
        "Do not jump to RequestTakeOver just because a site needs a password.",
        "use RequestTakeOver when RequestUserForm is not offered",
        "The handoff is the ask.",
        "After the Hand back, dispatch the Subagent again",
    ]
    assert all(each in chat for each in said), [each for each in said if each not in chat]
    assert [chat.find(each) for each in said] == sorted(chat.find(each) for each in said)
    assert "RequestTakeOver" not in routine
    assert "The exception is a computerUse Subagent" not in routine


def test_verification_audit_rule_appears_in_delegating_prompt_and_gates_tool_names() -> None:
    chat = _section(_chat(), "## Delegating and multitasking")
    routine = _section(_routine_run(), "# Delegating and multitasking")

    assert "where you set verification_criteria" in chat
    assert "concrete evidence for each criterion before you reply to the user." in chat
    assert "use Task with resume to have that executor fix and prove it;" in chat
    assert "where you set verification_criteria" in routine
    assert "concrete evidence for each criterion before you report back." in routine
    assert "before you reply to the user" not in routine

    chat_kind = kind("chat")
    assert delegating_prompt.delegating({"Shell", "Read"}, chat_kind, chat=True) == ""

    both = delegating_prompt.delegating({"Task", "Shell", "Read"}, chat_kind, chat=True)
    assert "do not re-run Shell, Read, or other tools yourself" in both

    shell_only = delegating_prompt.delegating({"Task", "Shell"}, chat_kind, chat=True)
    assert "do not re-run Shell or other tools yourself" in shell_only
    assert "Read" not in shell_only

    read_only = delegating_prompt.delegating({"Task", "Read"}, chat_kind, chat=True)
    assert "do not re-run Read or other tools yourself" in read_only
    assert "Shell" not in read_only

    neither = delegating_prompt.delegating({"Task"}, chat_kind, chat=True)
    assert "do not re-run other tools yourself" in neither
    assert "Shell" not in neither
    assert "Read" not in neither
