"""The delegation rules are written once (`delegating_prompt`) and read by the chat's v2 prompt,
the main instructions and every background run, each line worded for who is there and given
only with the tools it names (.scratch/verification-2026-11-03/issues/59-one-copy-of-the-
delegation-rules.md)."""

import base64
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from atlas.harness.prompt import build_system_prompt
from atlas.tools.registry import capability_names, kind_tools
from atlas.tools.toolsets import tools_in
from tests.api.cloud_computers import name_cloud_computer
from tests.harness.run_kinds import built, kind

STARTED = datetime(2026, 11, 4, 9, 30, tzinfo=UTC)
GROK_RULE = (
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
        assert GROK_RULE in each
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
    # This profile has no cloud computer, so the chat has no AwaitShell to stop commands with.
    assert "AwaitShell" not in chat


def test_videos_go_to_a_helper_through_tasks_file_attachments() -> None:
    # A card's discussion, which reads the main instructions.
    main = built(
        "discussion", trigger="job", surface="chat", model="deepseek-flash", started_at=STARTED
    )

    assert "in attachments" not in main
    assert "through Task file_attachments" in main or "Atlas has no video model yet" in main


def test_a_blocked_helper_is_reported_never_redone() -> None:
    # Issue 60: Grok Bot's "if it is denied or expires, that is the answer", and its slides
    # skill's "status: blocked: tell them … quote the error … resume the child".
    chat = _section(_chat(), "## Delegating and multitasking")
    routine = _section(_routine_run(), "# Delegating and multitasking")

    assert "When a Subagent reports it was blocked or failed, that is the answer" in chat
    assert "Don't redo the steps it tried or route around the block yourself" in chat
    assert "resume that Subagent with the same prompt" in chat
    assert "in your result rather than redoing its work" in routine


def test_the_chat_hands_the_user_the_screen_once_its_helper_reports_a_human_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Grok Bot's main agent: "If it stopped short or hit a step only the user can do, that's
    your cue to follow up or hand off the box", its sign-in order and "Do not jump to
    request_box_help just because a site needs a password", "The handoff is the ask"
    (`box-prompt.ts:34`, `:38-41`), and its skills' "After a receipt or a hand-back, dispatch the
    subagent again". The blocked-report rule gives way to it, and a run that can't hand over is
    never told to (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md)."""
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
