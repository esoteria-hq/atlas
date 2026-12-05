"""Everything the model reads calls the person Atlas works for "the user", never "the rep": every
toolset's tool definitions (descriptions and parameter descriptions, every tool configured or
not), every surface's system prompt with its skills and page instructions, and every bundled
skill's text (.scratch/instructions-rewrite/spec.md, point 3). Nor does it say "their" computer
for the user's (atlas/tools/AGENTS.md, Words the model and the user read)."""

import dataclasses
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import pytest

from atlas import paths
from atlas.api.page_chat import page_instructions
from atlas.harness.prompt import Trigger, build_system_prompt
from atlas.skills import catalog
from atlas.tools import declarations, registry
from atlas.tools.discovery import bridge_definitions
from atlas.tools.toolsets import TOOLSETS, tools_in
from tests.harness.run_kinds import kind

# "rep", "reps" and "rep's" as words: `ask_user`, "reply", "report" and "represent" never match,
# nor workout-planning's exercise term "reps in reserve", nor a quoted "rep" that is text to search
# for (monday-morning-briefing finds a board's owner column by a title containing "rep").
REP = re.compile(r"(?<!\")\brep(?:s|['’]s)?\b(?! in reserve)(?!\")", re.IGNORECASE)
# "their computer" or "their PC" for the user's: the step can't turn "their" into "your". (Their
# Mac predates the rule, in the Mac-only tools.)
THEIR_COMPUTER = re.compile(r"\b[Tt]heir (?:computer|PC)\b")
WRONG_WORDS = (REP, THEIR_COMPUTER)  # allow-word: rep
STARTED = datetime(2026, 10, 16, 9, 30, tzinfo=UTC)
# What a failure tells the developer to write instead.
FIX = (
    'Write "the user" (and "the user\'s computer") in every word the model reads: the words '
    "found are listed by where they are."
)


def _said(text: str) -> list[str]:
    return [match.group(0) for pattern in WRONG_WORDS for match in pattern.finditer(text)]


def _descriptions(value: Any) -> Iterator[str]:
    """Every description in a tool definition, its parameters' at any depth included."""
    if isinstance(value, dict):
        for key, inner in cast(dict[str, object], value).items():
            if key == "description" and isinstance(inner, str):
                yield inner
            else:
                yield from _descriptions(inner)
    elif isinstance(value, list):
        for inner in cast(list[object], value):
            yield from _descriptions(inner)


@pytest.fixture
def every_tool_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    # A tool whose configuration is missing here (an API key, a server) is left out of a
    # toolset's definitions; the words it would be offered with are checked all the same.
    for name, tool in list(declarations._TOOLS.items()):  # pyright: ignore[reportPrivateUsage] - the test reads every registered tool
        monkeypatch.setitem(
            declarations._TOOLS,  # pyright: ignore[reportPrivateUsage] - the test reads every registered tool
            name,
            dataclasses.replace(tool, check_fn=None),
        )


@pytest.mark.usefixtures("every_tool_configured")
@pytest.mark.parametrize("toolset", sorted(TOOLSETS))
def test_no_tool_definition_says_rep(toolset: str) -> None:
    offered = [*registry.definitions(toolset), *bridge_definitions()]

    said = {
        tool["name"]: words
        for tool in offered
        if (words := [w for text in _descriptions(tool) for w in _said(text)])
    }

    assert said == {}, FIX


def _prompt(trigger: Trigger, toolset: str, **given: Any) -> str:
    run = kind(toolset, subagent=given.pop("subagent", False))
    return build_system_prompt(
        # A routine's and a brief's run read the main instructions here, as before they read the
        # chat's (.scratch/run-kinds/issues/08).
        kind=run if run.subagent else dataclasses.replace(run, subagent_type=None),
        trigger=trigger,
        model="gpt-6-luna",
        started_at=STARTED,
        zone=given.pop("zone", ZoneInfo("Europe/Berlin")),
        tool_names={*tools_in(toolset), "GetDynamicTools", "CallDynamicTool"},
        **given,
    )


SURFACES: dict[str, tuple[Trigger, str, dict[str, Any]]] = {
    "chat": ("chat", "chat", {}),
    "chat, its zone unknown": ("chat", "chat", {"zone": None}),
    "compose": ("compose", "compose", {}),
    "routine": ("job", "routine", {"instructions": "Every Monday, list my quiet deals."}),
    "wake-up": ("event", "proactive", {}),
    "subagent": ("chat", "child", {"subagent": True, "instructions": "Read the Acme thread."}),
    "routine discussion": ("job", "discussion", {"surface": "chat"}),
    "brief": ("event", "brief", {}),
    "rolodex page": ("chat", "chat", {"instructions": page_instructions("rolodex")}),
    "document page": ("chat", "chat", {"instructions": page_instructions("document")}),
    "meeting page": ("chat", "chat", {"instructions": page_instructions("meeting")}),
}


@pytest.mark.usefixtures("every_tool_configured")
@pytest.mark.parametrize("surface", list(SURFACES))
def test_no_system_prompt_says_rep(surface: str, isolated_home: Path) -> None:
    (isolated_home / "memories").mkdir()
    (isolated_home / "memories" / "USER.md").write_text("Name: Dana.")
    (isolated_home / "memories" / "MEMORY.md").write_text("Sells Atlas Cloud.")
    trigger, toolset, given = SURFACES[surface]

    text = _prompt(trigger, toolset, **given)

    # Compose's skills are listed in its <agent_skills> block alone.
    assert ("<agent_skills>" if surface == "compose" else "# Skills") in text
    assert _said(text) == [], FIX


def test_the_rolodex_readings_prompt_never_says_rep(isolated_home: Path) -> None:
    text = _prompt("job", "rolodex_reading", surface="rolodex")

    assert "# Keeping the Rolodex" in text
    assert _said(text) == [], FIX


# The runs nobody watches that read a prompt of their own, each with a heading only it has, so the
# test knows which prompt it read.
BACKGROUND: dict[str, tuple[Trigger, str, dict[str, Any], str]] = {
    "coordinator": ("job", "coordinator", {"surface": "coordinator"}, "## Deciding"),
    "round": ("round", "round", {"surface": "coordinator"}, "## Doing rounds"),
    "financial": ("job", "financial", {"surface": "financial"}, "# Financial research"),
    "tidy-up": ("round", "tidy_up", {"surface": "tidy_up"}, "## The hourly tidy-up"),
    "settle": ("round", "tidy_up", {"surface": "settle"}, "## Settling new cards"),
    "items cleanup": ("round", "tidy_up", {"surface": "items_cleanup"}, "## Open items cleanup"),
    "first discovery": ("job", "first_discovery", {}, "# First useful discovery"),
}


@pytest.mark.usefixtures("every_tool_configured")
@pytest.mark.parametrize("run", list(BACKGROUND))
def test_no_background_runs_prompt_says_rep(run: str, isolated_home: Path) -> None:
    trigger, toolset, given, heading = BACKGROUND[run]

    text = _prompt(trigger, toolset, **given)

    assert heading in text
    assert _said(text) == [], FIX


def test_no_bundled_skill_says_rep() -> None:
    bundled = [skill for skill in catalog.catalog() if skill.origin == "bundled"]
    texts = {
        f"{skill.name}/{member}": catalog.read_member(skill.directory, member).decode()
        for skill in bundled
        for member in catalog.members(skill.directory)
        if member.endswith(".md")
    }
    texts["README.md"] = (paths.bundled_skills_dir() / "README.md").read_text()

    said = {name: words for name, text in texts.items() if (words := _said(text))}

    assert bundled
    assert said == {}, FIX
