"""Which tools each kind of run has defined in every request, with the rest found through
GetDynamicTools: a shared core, plus what that kind of run ends in or asks with."""

import base64
import json
import re

import pytest

from atlas import config
from atlas.tools.registry import assemble_tools, definitions, narrow_tools, subagent_manifest
from atlas.tools.toolsets import (
    ASK_USER_QUESTION,
    BROWSER_ASK_USER,
    DRIVES_THE_USERS_COMPUTER,
    LEAVE_LOGIN_CARD,
    REQUEST_USER_FORM,
    TOOLSETS,
    USERS_SIGN_INS,
    drives_the_screen,
)
from tests.api.cloud_computers import name_cloud_computer

BRIDGES = {"GetDynamicTools", "CallDynamicTool"}
CORE = {
    "UpdateMemory",
    "RecallMemory",
    "TodoWrite",
    "SearchPastChats",
    "ReadTranscript",
    "Skill",
    "ReadRolodexIndex",
    "SearchRolodex",
    "ReadRolodexFile",
    "SearchEmailThreads",
    "ReadEmailThread",
    "SaveEmailDraft",
    "Task",
    "CheckSubagent",
    "MessageSubagent",
    "StopSubagent",
    "Read",
    "SearchFiles",
    "WriteFile",
    "EditFile",
    "WebSearch",
    "WebFetch",
    "PublishFile",
    "ReadPageElements",
    "Shell",
}
# The browser tools defined up front where a run drives the browser itself: Compose, and a
# Subagent. A run that can start Subagents hands driving to a computerUse one.
DRIVING = {
    "OpenUrl",
    "ClickElement",
    "TypeIntoElement",
    "FindPageElements",
    "FetchPageFile",
    "ListDownloads",
    "WaitForPage",
}
# Handing the user the screen, defined in the user's own conversation: it holds it, and a
# Subagent's type withholds it
# (docs/adr/2026-11-19-the-chat-hands-the-user-the-screen.md).
HANDS_OVER = {BROWSER_ASK_USER}


@pytest.fixture(autouse=True)
def everything_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    name_cloud_computer()
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")


def _defined(toolset: str) -> set[str]:
    return {tool["name"] for tool in assemble_tools(toolset)[0]} - BRIDGES


@pytest.mark.parametrize(
    "toolset,added",
    [
        (
            "compose",
            # Compose looks at the screen and does its own work: it starts no Subagent. It keeps
            # the user's standing checks, as their chat does.
            {
                ASK_USER_QUESTION,
                "UpdateOpenItems",
                "UpdateStandingChecks",
                "UpdateLessons",
                "UpdateRoutine",
                "ProposeRuleChange",
            },
        ),
        (
            "proactive",
            {
                ASK_USER_QUESTION,
                LEAVE_LOGIN_CARD,
                "UpdateOpenItems",
                "UpdateRoutineProgress",
                "PublishResultCard",
            },
        ),
        # A brief can't ask the user: nobody is in its run
        # (docs/adr/2026-11-04-built-in-briefs-get-a-routines-tools.md).
        ("brief", {"UpdateRoutine", LEAVE_LOGIN_CARD, "SetBriefCategory"}),
        (
            "discussion",
            {
                ASK_USER_QUESTION,
                REQUEST_USER_FORM,
                "UpdateOpenItems",
                "PublishResultCard",
                *HANDS_OVER,
            },
        ),
        (
            "brief_discussion",
            {
                ASK_USER_QUESTION,
                REQUEST_USER_FORM,
                "UpdateOpenItems",
                "PublishResultCard",
                "UpdateBriefNotes",
                "UpdateSkill",
                *HANDS_OVER,
            },
        ),
        # A Subagent also defines driving the user's own apps, which only a userComputerUse
        # one is permitted.
        ("child", DRIVING | HANDS_OVER | DRIVES_THE_USERS_COMPUTER),
    ],
)
def test_each_kind_of_run_defines_the_core_and_its_own_additions(
    toolset: str, added: set[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # A profile with no Vault key, which defines no Vault tool.
    monkeypatch.delenv("ATLAS_VAULT_KEY")
    # A Compose press hands no work to a Subagent and does none on the cloud computer
    # (toolsets._DELEGATES, toolsets._ON_THE_CLOUD_COMPUTER).
    core = CORE - DELEGATES - ON_THE_CLOUD_COMPUTER if toolset == "compose" else CORE
    assert _defined(toolset) == core | added


DELEGATES = frozenset({"Task", "CheckSubagent", "MessageSubagent", "StopSubagent"})
ON_THE_CLOUD_COMPUTER = frozenset(
    {
        "Shell",
        "AwaitShell",
        "WriteFile",
        "EditFile",
        "DeleteFile",
        "SearchFiles",
        "RunSkillHelper",
        "CloneGitHubRepository",
        "PublishGitHubBranch",
        "CheckGitHubWrite",
    }
)


# The 21 always-sent tools, the two dynamic tools among them
# (.scratch/atlas-harness-v2/spec.md, Tools, Always sent (21)), the web tools, which a sales
# agent researching accounts and people reaches for in most chats, and the news tools, whose
# stories show as headline cards only when the chat calls them itself
# (docs/adr/2026-11-07-a-chat-sends-its-news-tools.md): a feed the user added needs nothing more,
# Hacker News and Reddit are sent while switched on or connected.
CHAT_ALWAYS_SENT = {
    "SendToUser",
    "ReactToMessage",
    "SetStatus",
    "UpdateMemory",
    "RecallMemory",
    "UpdateRoutine",
    "Shell",
    "Read",
    "Skill",
    "Screenshot",
    "GetDynamicTools",
    "CallDynamicTool",
    "Task",
    "SearchRolodex",
    "ReadRolodexFile",
    "UpdateRolodex",
    "UpdateOpenItems",
    "SearchEmailThreads",
    "ReadEmailThread",
    "ListCalendarEvents",
    "DraftExternalMessage",
    "WebSearch",
    "WebFetch",
    "ReadFeed",
    # Left out when the chat is pinned while Reddit isn't connected (`registry.unserved_sent`).
    "SearchReddit",
    "ListSubredditPosts",
}


HACKER_NEWS = {"SearchHackerNews", "ListHackerNewsStories"}


def test_a_chat_defines_exactly_the_28_always_sent_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")

    tools, _ = assemble_tools("chat")

    # Hacker News starts on (docs/adr/2026-11-07-hacker-news-starts-on.md).
    assert len(tools) == 28
    assert {tool["name"] for tool in tools} == CHAT_ALWAYS_SENT | HACKER_NEWS


def test_a_chat_sends_hacker_news_story_tools_until_it_is_switched_off() -> None:
    # Found only through GetDynamicTools, they lost to WebFetch on hn.algolia.com or a Subagent,
    # and neither shows a story as its card (verify run 2026-11-07-09-39-24-17491).
    assert {tool["name"] for tool in assemble_tools("chat")[0]} == CHAT_ALWAYS_SENT | HACKER_NEWS

    config.save_public_research("hacker_news", False)

    assert {tool["name"] for tool in assemble_tools("chat")[0]} == CHAT_ALWAYS_SENT


def test_a_chat_without_a_cloud_computer_still_sends_its_screenshot_and_shell(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A tool that can't run here stays listed and answers with what to do instead.
    monkeypatch.setattr(config, "has_cloud_computer", lambda: False)
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")

    assert {tool["name"] for tool in assemble_tools("chat")[0]} == CHAT_ALWAYS_SENT | HACKER_NEWS


def test_a_login_cards_sign_in_defines_its_whole_toolset_with_nothing_to_find(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    tools, _ = assemble_tools("sign_in")
    names = {tool["name"] for tool in tools}
    assert not names & BRIDGES
    assert {
        "ListVaultEntries",
        "FillVaultLogin",
        REQUEST_USER_FORM,
        "RemapSecureFormFields",
        BROWSER_ASK_USER,
        "ClickElement",
    } <= names
    assert not {"SaveVaultEntry", "UsePasswordManager", "UpdateMemory", "Shell"} & names


def test_a_routines_run_defines_the_core_but_the_sign_in_hand_off_and_its_run_controls() -> None:
    assert _defined("routine") == (CORE - {BROWSER_ASK_USER}) | {
        "UpdateRoutine",
        "UpdateRoutineProgress",
        "PublishResultCard",
        LEAVE_LOGIN_CARD,
    }


def test_the_rest_of_a_toolset_stays_discoverable_behind_the_bridges() -> None:
    tools, catalog = assemble_tools("chat")
    names = {tool["name"] for tool in tools}
    assert names >= BRIDGES
    assert {"EditCrmRecord", "SendEmail", "RecordScreen", "AskToConnect", "TodoWrite"} <= {
        tool["name"] for tool in catalog
    } - names


@pytest.mark.parametrize(
    "toolset", ["chat", "routine", "proactive", "brief", "discussion", "brief_discussion"]
)
def test_a_run_that_can_start_subagents_is_not_offered_driving_the_screen(toolset: str) -> None:
    tools, catalog = assemble_tools(toolset)
    offered = {tool["name"] for tool in tools} | {tool["name"] for tool in catalog}
    assert "Task" in offered
    assert not offered & drives_the_screen()
    assert not offered & DRIVES_THE_USERS_COMPUTER
    assert {"ReadPageElements", "Screenshot"} <= offered


@pytest.mark.parametrize(
    "toolset", ["compose", "wake_up", "round", "connection_assessment", "first_discovery"]
)
def test_compose_and_atlas_s_first_runs_only_look_at_the_screen(toolset: str) -> None:
    offered = set(TOOLSETS[toolset])
    assert not offered & {"ClickElement", "OpenUrl", "TypeIntoElement", "Computer"}
    assert not offered & drives_the_screen()
    assert {"ReadPageElements", "Screenshot"} <= offered


@pytest.mark.parametrize("toolset", ["connection_assessment", "first_discovery"])
def test_atlas_s_first_runs_on_a_connection_are_offered_nothing_that_waits_on_the_user(
    toolset: str,
) -> None:
    # A recording can wait on a sign-in or Take over; these runs end once they know what needs
    # the user, and leave a later check to ask.
    def offered(toolset: str) -> set[str]:
        tools, catalog = assemble_tools(toolset)
        return {tool["name"] for tool in [*tools, *catalog]}

    recordings = {"RecordScreen", "PublishScreenRecording"}
    assert recordings <= offered("wake_up")
    assert not offered(toolset) & recordings
    assert not offered(toolset) & {"AskUserQuestion", "RequestTakeOver", "Task", "CheckSubagent"}


def test_only_a_computer_use_subagent_drives_the_screen() -> None:
    # Every Subagent starts from the "child" toolset; its type's manifest decides what it drives.
    driving = {"ClickElement", "OpenUrl", "Computer"}
    assert driving <= set(TOOLSETS["child"])
    for subagent_type in ("executor", "knowledgeWork", "userComputerUse", "routineRun"):
        assert not driving & subagent_manifest(subagent_type).gives, subagent_type
    assert driving <= subagent_manifest("computerUse").gives


def test_a_retired_tool_is_never_defined() -> None:
    assert "ReadRetainedSource" not in _defined("chat")
    assert "ReadRetainedSource" not in _defined("routine")


def test_narrowing_a_run_keeps_its_kind_of_run_defined_tools_that_remain_allowed() -> None:
    tools, catalog = assemble_tools("routine")
    allowed = {
        "UpdateRoutineProgress",
        "PublishResultCard",
        "UpdateMemory",
        "EditCrmRecord",
        "ListRolodexLinks",
    }

    narrowed, narrowed_catalog = narrow_tools(tools, catalog, allowed)

    assert {tool["name"] for tool in narrowed} - BRIDGES == {
        "UpdateRoutineProgress",
        "PublishResultCard",
        "UpdateMemory",
    }
    assert {tool["name"] for tool in narrowed_catalog} == allowed


def test_a_routines_run_never_holds_the_users_sign_ins_and_leaves_a_login_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32))).decode())
    routine = set(TOOLSETS["routine"])

    assert LEAVE_LOGIN_CARD in routine
    assert not routine & USERS_SIGN_INS
    private_fills = {"FillVaultLogin", "EnterSignInCode", "UsePasswordManager", REQUEST_USER_FORM}
    tools, catalog = assemble_tools("chat")
    assert private_fills <= {tool["name"] for tool in [*tools, *catalog]}
    assert "FillVaultLogin" not in drives_the_screen()
    browser = subagent_manifest("computerUse")
    assert not private_fills & browser.gives
    assert all(browser.reason(name) for name in private_fills)


@pytest.mark.parametrize("toolset", ["routine", "proactive", "wake_up", "child", "compose"])
def test_only_the_users_chat_asks_for_a_secret_and_the_rest_name_the_missing_key(
    toolset: str,
) -> None:
    """Helpers and routine runs can't send a secret request: they carry on without the
    key and name it in their result, and the user's chat asks
    (docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md)."""
    assert "RequestSecret" not in TOOLSETS[toolset]
    for subagent_type in ("executor", "knowledgeWork", "computerUse"):
        assert "RequestSecret" not in subagent_manifest(subagent_type).gives
    terminal = next(tool for tool in definitions("chat") if tool["name"] == "Shell")
    assert (
        "elsewhere (a routine, a Subagent) carry on without it and name the missing $NAME"
        in (terminal["description"])
    )
    ask = next(tool for tool in definitions("chat") if tool["name"] == "RequestSecret")
    assert (
        "when a Subagent's or a routine's result names a key it was missing" in (ask["description"])
    )


# A folder the home folder replaced (`work/`, `downloads/`, `shared/`, `projects/`), written
# bare rather than as `~/downloads/`, or named in words ("the work folder", "downloads folder").
OLD_FOLDER = re.compile(
    r"(?<![\w~/.-])(?:work|downloads|shared|projects)/"
    r"|\b(?:work|downloads|shared|projects) (?:or \w+ )?folders?\b"
)


def test_no_tool_describes_the_cloud_computers_files_by_the_old_folder_names() -> None:
    name_cloud_computer()

    named = {
        tool["name"]: found
        for toolset in TOOLSETS
        for tool in definitions(toolset)
        if (found := OLD_FOLDER.findall(json.dumps(tool)))
    }

    assert named == {}
