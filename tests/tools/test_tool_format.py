"""Every tool in one format, Grok Bot's (.scratch/atlas-harness-v2/spec.md, Tools: One format):
named PascalCase with the verb first or one of Grok Bot's bare nouns, described, and every
argument described, every registered tool with none excepted
(docs/adr/2026-11-02-every-tool-takes-grok-bots-format.md). Every old tool name (`atlas.tool_names`)
reaches a registered tool, none is registered, and engine code names none."""

import ast
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

import atlas
from atlas.tool_names import (
    OLD_ARGUMENT_NAMES,
    OLD_TOOL_ACTIONS,
    OLD_TOOL_NAMES,
    USERS_MAC,
    current_arguments,
    current_call,
    current_names,
    current_tool_call,
)
from atlas.tools import registry
from atlas.tools.discovery import DynamicCall, named_call
from atlas.tools.registry import JsonObject, register, registered_names, schema_of, unregister

BARE_NOUNS = frozenset({"Shell", "Read", "Skill", "Screenshot", "Task", "Computer"})
# Old names the engine also uses for something else, which the scan for old names can't tell
# apart: "routine" is also a toolset, a run's surface and a card's origin. Their renames are
# checked by hand (`rg '"routine"' atlas`).
ALSO_A_WORD = frozenset({"routine"})
# The verb, then the rest of the name a capitalised word at a time ("ReadFeed", "ReadXPost").
_VERB_FIRST = re.compile(r"[A-Z][a-z]+(?:[A-Z][a-z0-9]*)+")
# When not to use it, as Grok Bot says it: a sentence that opens "Not" ("Not URLs (WebFetch,
# curl)"), or says "not for", "don't use", "instead" or "prefer" ("Prefer this tool over
# grepping memory folders.").
_WHEN_NOT = re.compile(
    r"(?:^|[.!?:;]\s+|\n\s*)Not\b|\bnot for\b|\bdon't use\b|\bdo not use\b|\binstead\b|\bprefer\b",
    re.IGNORECASE,
)
# What it returns: a sentence that says "returns" ("Returns its status, how long it has been
# running, …").
_RETURNS = re.compile(r"\breturns?\b", re.IGNORECASE)
# Grok Bot's own words, taken whole, which say what comes back without the word: Task's "Its final
# message comes back to you", StopSubagent's "this tool's result is the confirmation, and it lists
# exactly which ids were stopped".
_GROK_SAYS_WHAT_COMES_BACK = frozenset({"Task", "StopSubagent"})


def _in_format(name: str) -> bool:
    return name in BARE_NOUNS or _VERB_FIRST.fullmatch(name) is not None


def _problems(name: str) -> Iterator[str]:
    schema: JsonObject = schema_of(name) or {}
    description = str(schema.get("description", ""))
    if not _in_format(name):
        yield f"{name}: not PascalCase with the verb first, nor one of {sorted(BARE_NOUNS)}"
    if not description.strip():
        yield f"{name}: no description"
    if not _WHEN_NOT.search(description):
        yield f"{name}: its description never says when not to use it"
    if not _RETURNS.search(description) and name not in _GROK_SAYS_WHAT_COMES_BACK:
        yield f"{name}: its description never says what it returns"
    properties: dict[str, Any] = schema.get("parameters", {}).get("properties", {})
    for argument, spec in properties.items():
        if not str(spec.get("description", "")).strip():
            yield f"{name}: argument {argument} has no description"


def format_problems() -> list[str]:
    """What breaks the format, for every registered tool."""
    return [problem for name in sorted(registered_names()) for problem in _problems(name)]


def test_every_tool_is_in_the_one_format() -> None:
    problems = format_problems()

    assert not problems, "\n".join(problems)


def _handler(_arguments: JsonObject, _context: object) -> str:
    return "{}"


@pytest.fixture
def made_up_tools() -> Iterator[None]:
    query = {"type": "object", "properties": {"query": {"type": "string"}}}
    described = {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "What to look for."}},
    }
    register(
        "gadget_search",
        {"description": "Search gadgets.", "parameters": described},
        _handler,
        namespace="atlas",
        step=("search", "gadgets"),
    )
    register(
        "SearchGadgets",
        {"description": "Search gadgets.", "parameters": query},
        _handler,
        namespace="atlas",
        step=("search", "gadgets"),
    )
    register(
        "GadgetFinder",
        {"description": "", "parameters": described},
        _handler,
        namespace="atlas",
        step=("search", "gadgets"),
    )
    register(
        "ListGadgets",
        {
            "description": "List gadgets. Not for one gadget in full (ReadGadget). Returns each "
            "gadget's name.",
            "parameters": described,
        },
        _handler,
        namespace="atlas",
        step=("search", "gadgets"),
    )
    yield
    for name in ("gadget_search", "SearchGadgets", "GadgetFinder", "ListGadgets"):
        unregister(name)


@pytest.mark.usefixtures("made_up_tools")
def test_the_check_names_each_tool_that_breaks_the_format() -> None:
    problems = format_problems()

    assert "SearchGadgets: argument query has no description" in problems
    assert "SearchGadgets: its description never says when not to use it" in problems
    assert "SearchGadgets: its description never says what it returns" in problems
    assert "GadgetFinder: no description" in problems
    assert not [problem for problem in problems if problem.startswith("ListGadgets")]
    assert any(problem.startswith("gadget_search: not PascalCase") for problem in problems)


def test_every_old_name_reaches_a_tool_registered_under_its_name_now() -> None:
    registered = registered_names()

    assert set(OLD_TOOL_NAMES.values()) <= registered
    assert not set(OLD_TOOL_NAMES) & registered


def test_a_gates_fact_is_read_by_the_tools_name_now_and_never_by_an_old_one() -> None:
    # GitHub's own `delete_file` action shares Atlas's old name for DeleteFile.
    assert registry.declaration("delete_file") is registry.declaration("DeleteFile") is not None
    assert registry.declared_now("delete_file") is None
    assert registry.effects("delete_file") == registry.ONLY_READS
    assert registry.effects("DeleteFile") != registry.ONLY_READS
    assert registry.row_of("email_send") is None
    assert registry.row_of("SendEmail") is not None


def test_every_old_argument_name_reaches_an_argument_its_tool_takes_now() -> None:
    taken = {
        (tool, argument)
        for tool in OLD_ARGUMENT_NAMES
        for argument in (schema_of(tool) or {}).get("parameters", {}).get("properties", {})
    }

    assert {
        (tool, now) for tool, renamed in OLD_ARGUMENT_NAMES.items() for now in renamed.values()
    } <= taken
    assert (
        not {(tool, old) for tool, renamed in OLD_ARGUMENT_NAMES.items() for old in renamed} & taken
    )


def test_a_call_by_old_names_reads_as_its_tool_takes_it_now() -> None:
    old = '{"task_id": "t1", "text": "Only the current contract."}'

    name, arguments = current_call("subagent_message", old)

    assert name == "MessageSubagent"
    assert json.loads(arguments) == {"subagent_id": "t1", "message": "Only the current contract."}
    # A call already in the names now goes byte for byte as it was written.
    assert current_call("Task", '{"prompt":  "x"}') == ("Task", '{"prompt":  "x"}')
    # Given under both names, the name now wins.
    assert current_arguments("CheckSubagent", {"task_id": "old", "subagent_id": "new"}) == {
        "subagent_id": "new"
    }


def test_every_merged_old_name_stands_for_an_action_its_tool_takes_now() -> None:
    for old, implied in OLD_TOOL_ACTIONS.items():
        properties = (schema_of(OLD_TOOL_NAMES[old]) or {})["parameters"]["properties"]

        # Most stand for an `action`; document_edit for WriteDocument's `mode` edit.
        for argument, value in implied.items():
            assert value in properties[argument]["enum"], old


def test_a_call_by_a_merged_old_name_is_the_action_that_tool_was() -> None:
    name, arguments = current_call("rolodex_log", '{"kind": "lint", "what": "two pages merged"}')

    assert name == "UpdateRolodex"
    assert json.loads(arguments) == {"action": "log", "kind": "lint", "what": "two pages merged"}
    # The old name did one thing, so its action wins over one the call gives.
    assert current_arguments("rolodex_forget", {"action": "write", "why": "asked"}) == {
        "action": "forget",
        "why": "asked",
    }
    # Called by the name now, the call's own action stands.
    assert current_arguments("UpdateRolodex", {"action": "undo"}) == {"action": "undo"}


def test_an_old_copy_goes_to_download_file_or_copy_to_cloud_computer_by_its_file() -> None:
    drive = {"file_id": "d1", "account": "dana@acme.com"}
    sent = {"message_file_id": "m1"}

    assert current_tool_call("copy_to_cloud_computer", drive) == ("DownloadFile", drive)
    # Its `path` was a file on the cloud computer, never computer_path on the user's Mac.
    for named in (sent, {"path": "~/uploads/prices.csv"}):
        assert current_tool_call("copy_to_cloud_computer", named) == (
            "CopyToCloudComputer",
            {"from": named},
        )
    assert {"CopyToCloudComputer", "DownloadFile"} <= current_names(["copy_to_cloud_computer"])


@pytest.mark.parametrize("device", ["", " ", None, 1])
@pytest.mark.parametrize(("old", "now"), [("mac_command_run", "Shell"), ("mac_file_read", "Read")])
def test_an_old_mac_tools_call_naming_no_mac_still_goes_to_the_users_mac(
    old: str, now: str, device: object
) -> None:
    # A blank device_id names no Mac; left blank it would take the call to the cloud computer.
    name, arguments = current_tool_call(old, {"command": "ls", "device_id": device})

    assert (name, arguments["machineId"]) == (now, USERS_MAC)
    assert current_tool_call(old, {"device_id": "mac-1"})[1]["machineId"] == "mac-1"


def test_a_merged_old_name_called_through_call_dynamic_tool_is_its_action() -> None:
    call = named_call(
        {
            "namespace": "atlas",
            "toolName": "rolodex_log",
            "arguments": {"kind": "lint", "what": "x"},
        }
    )

    assert isinstance(call, DynamicCall)
    assert (call.name, call.arguments) == (
        "UpdateRolodex",
        {"action": "log", "kind": "lint", "what": "x"},
    )


# Old names the engine also uses for something else, which the scan can't tell apart: "memory" is
# MEMORY.md's target and What Atlas knows' link; "prospect_list" a credits card's field;
# "your_voice" a background job's task; "brief_note" a What Atlas knows item's kind and a kept
# note's result; "open_items" the table and a thread's related work; "patch" an HTTP verb and the
# cloud computer's file action; "standing_checks" what a Lessons offer changes and a key of the
# Lessons review's message. Their renames were checked by hand.
_ALSO_NOT_A_TOOL = frozenset(
    {
        "memory",
        "prospect_list",
        "your_voice",
        "brief_note",
        "open_items",
        "patch",
        "standing_checks",
    }
)


def test_engine_code_names_no_tool_by_an_old_name() -> None:
    """A renamed tool keeps no old name in a toolset, a group, a set of effects or a lookup, where
    a name nothing calls by would quietly drop the tool or its checks."""
    engine = Path(atlas.__file__).parent
    named = [
        f"{path.relative_to(engine.parent)}:{node.lineno} {node.value}"
        for path in sorted(engine.rglob("*.py"))
        if path != engine / "tool_names.py"
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant)
        and node.value in OLD_TOOL_NAMES
        and node.value not in _ALSO_NOT_A_TOOL | ALSO_A_WORD
        and (path.relative_to(engine.parent).as_posix(), node.value) not in _NOT_TOOLS
    ]

    assert not named, "Name these tools as they are now:\n" + "\n".join(named)


# Words that are an old tool's name and, here, something else: the old Rolodex's full-text table,
# which the carry-over still empties; a cost card's prospect list, a field its stored payload
# keeps; and each paid research request's operation, which names its price and bound in the
# user's research_rates in config.yaml (`config_supplies.research_rate`).
_PAID_RESEARCH_OPERATIONS = {
    "atlas/api/paid_tools.py": ("web_search",),
    "atlas/config_supplies.py": ("reddit_read",),
    "atlas/connections/public_x.py": ("x_official_search", "x_official_timeline"),
    "atlas/connections/reddit.py": ("reddit_read", "reddit_search", "reddit_subreddit"),
    "atlas/connections/scrapecreators.py": (
        "tiktok_profile",
        "tiktok_videos",
        "tiktok_search",
        "tiktok_read",
        "tiktok_transcript",
        "tiktok_comments",
        "linkedin_profile",
        "linkedin_company",
        "linkedin_posts",
        "youtube_transcript",
    ),
    "atlas/connections/xquik.py": ("xquik_search", "xquik_timeline"),
}
_NOT_TOOLS = frozenset(
    {
        ("atlas/store/rolodex_carry_over.py", "rolodex_search"),
        # Forget everything's ledger names stored tables, including names that tools once had.
        ("atlas/store/forget_everything_tables.py", "routine_progress"),
        ("atlas/store/forget_everything_tables.py", "messaging_events"),
        ("atlas/store/forget_everything_tables.py", "rolodex_search"),
        ("atlas/store/forget_everything_tables.py", "made_files"),
        ("atlas/store/forget_everything_tables.py", "github_repositories"),
        ("atlas/api/card_bodies.py", "prospect_list"),
        ("atlas/tools/prospects_enrich.py", "prospect_list"),
        ("atlas/tools/prospects_research.py", "prospect_list"),
        # An app the cloud computer opens; a CRM vendor's own tools, and GitHub's MCP action,
        # which keep their ids however Atlas's tools were once named.
        ("atlas/tools/computer.py", "terminal"),
        ("atlas/apps_crm.py", "read_file"),
        ("atlas/apps_crm.py", "search_files"),
        ("atlas/github_sheet.py", "delete_file"),
        # Codex's own setting that switches its web search off, on the user's ChatGPT plan.
        ("atlas/harness/codex_program.py", "web_search"),
        *(
            (path, operation)
            for path, operations in _PAID_RESEARCH_OPERATIONS.items()
            for operation in operations
        ),
    }
)
