"""GetDynamicTools, given tool_search's words (its old name's arguments), finds the tool a request
needs from the request's own words, however the tool's description happens to say it: each query
here must put the right tool in the first three."""

import json
import logging
from collections.abc import Callable, Iterator
from contextlib import closing

import pytest

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.discovery import validate_call
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import JsonObject, ToolContext, definitions, subagent_manifest
from atlas.tools.toolsets import drives_the_screen
from tests.api.cloud_computers import name_cloud_computer


def _context(toolset: str, keep: Callable[[str], bool] = lambda _: True) -> Iterator[ToolContext]:
    """A catalog of `toolset`'s tools that `keep`, with everything configured: the cloud computer
    and the web tools."""
    name_cloud_computer()
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("TAVILY_API_KEY", "tvly-test")
        catalog = [tool for tool in definitions(toolset) if keep(tool["name"])]
    with closing(connect()) as database:
        yield ToolContext(
            "search",
            MemoryStore(),
            database,
            trigger="chat",
            tool_catalog=catalog,
            offered=frozenset(tool["name"] for tool in catalog),
        )


@pytest.fixture
def chat() -> Iterator[ToolContext]:
    """A chat run's catalog."""
    yield from _context("chat")


@pytest.fixture
def computer_use() -> Iterator[ToolContext]:
    """A computerUse Subagent's catalog: the one run that drives the browser."""
    gives = subagent_manifest("computerUse").gives
    yield from _context("child", lambda name: name in gives)


def _top(query: str, context: ToolContext, limit: int = 3) -> list[str]:
    found = json.loads(get_dynamic_tools({"query": query, "limit": limit}, context))
    return [tool["name"] for tool in found["tools"]]


@pytest.mark.parametrize(
    "query,tool",
    [
        ("am I free Thursday afternoon", "FindFreeTime"),
        ("what code projects do I have on my Mac", "CodingAgent"),
        ("what have you learned about what to bring me", "UpdateLessons"),
        ("what's on my calendar tomorrow", "ListCalendarEvents"),
        ("availability", "FindFreeTime"),
        ("book a meeting with Sam next week", "EditCalendarEvent"),
        ("make a presentation", "WriteDocument"),
        ("update the spreadsheet", "WriteDocument"),
        ("move the Acme deal to won", "EditCrmRecord"),
        ("run a script", "Shell"),
        ("schedule a check next Monday", "UpdateRoutine"),
        ("reply on Slack", "DraftExternalMessage"),
        (
            "Linear list/search issues and projects current workspace read issue lists",
            "SearchLinear",
        ),
        ("search Linear projects teams members labels states", "SearchLinear"),
        ("list Linear workspace issues", "SearchLinear"),
        ("read Linear issue comments", "ListLinearComments"),
        ("read Linear project context", "ReadLinearProject"),
        ("create a Linear issue", "CreateLinearIssue"),
        ("look at the page in the browser", "ReadPageElements"),
        ("LinkedIn profile of Priya Shah", "ReadLinkedInProfile"),
        ("what links did Annapurna send me on WhatsApp", "Shell"),
        ("read my Telegram chats", "Shell"),
        ("look at an app's saved data on my computer", "Shell"),
        ("which apps are installed on my Mac", "Shell"),
        ("check the app's settings and logs", "Shell"),
        # A PascalCase name counts as its words.
        ("rolodex changes history", "ListRolodexHistory"),
        ("undo a change to a rolodex page", "UpdateRolodex"),
    ],
)
def test_a_request_finds_its_tool_in_the_first_three(
    query: str, tool: str, chat: ToolContext
) -> None:
    assert tool in _top(query, chat)


@pytest.mark.parametrize(
    "query,tool",
    [
        ("click the sign up button on the website", "ClickElement"),
        ("open a page in the browser", "OpenUrl"),
    ],
)
def test_a_browsing_request_finds_its_tool_in_computer_uses_first_three(
    query: str, tool: str, computer_use: ToolContext
) -> None:
    assert tool in _top(query, computer_use)


@pytest.mark.parametrize(
    "query", ["click the sign up button on the website", "open a page in the browser"]
)
def test_a_chat_never_finds_a_tool_that_drives_the_browser(query: str, chat: ToolContext) -> None:
    assert not set(_top(query, chat, limit=10)) & drives_the_screen()


def test_word_forms_match_each_other(chat: ToolContext) -> None:
    assert "EditCalendarEvent" in _top("scheduling meetings", chat)


def test_each_search_and_call_target_is_logged_for_counting_use(
    chat: ToolContext, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="atlas.tools"):
        found = _top("availability", chat)
        validate_call(
            {"namespace": "atlas", "toolName": "ListRolodexHistory", "arguments": {}}, chat
        )

    logged = [
        json.loads(record.getMessage().split(" ", 1)[1])
        for record in caplog.records
        if record.getMessage().startswith(("GetDynamicTools ", "CallDynamicTool "))
    ]
    assert logged == [
        {"event": "GetDynamicTools", "trigger": "chat", "query": "availability", "found": found},
        {"event": "CallDynamicTool", "trigger": "chat", "target": "ListRolodexHistory"},
    ]


@pytest.mark.parametrize(
    ("tool", "arguments"),
    [
        ("ListMachines", {}),
        ("FetchConnectedActivity", {"source": "codex"}),
        ("SearchComputerFiles", {"name": "invoice"}),
        ("ListComputerFolder", {"path": "~/Documents"}),
    ],
)
def test_a_call_naming_the_mac_namespace_a_tool_moved_out_of_still_reaches_it(
    tool: str, arguments: JsonObject, chat: ToolContext
) -> None:
    # These were in "mac" until "computer" held what any of the user's computers serves; a stored
    # skill or a model's habit still names "mac".
    call = validate_call({"namespace": "mac", "toolName": tool, "arguments": arguments}, chat)

    assert not isinstance(call, str), call
    assert call.name == tool
