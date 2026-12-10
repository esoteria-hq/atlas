"""Every tool that makes a card the user decides takes its heading, and in Atlas's own work its
quiet, and only those do. The heading goes on each card the call made whose own sources write
its dollar figures."""

import json
import re
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

import pytest

import atlas.tools
from atlas.memory.store import MemoryStore
from atlas.store import sessions
from atlas.store.approvals import create_card, find_card
from atlas.store.db import connect
from atlas.tools.card_arrival import quiet_offered
from atlas.tools.card_headings import give_heading
from atlas.tools.registry import (
    Effects,
    JsonObject,
    ToolContext,
    definitions,
    dispatch,
    register,
    registered_names,
    unregister,
)
from atlas.tools.tool_context import RunContext
from atlas.tools.tool_effects import makes_cards
from atlas.tools.toolsets import TOOLSETS

NOW = 1791532800.0
_PROPOSES = re.compile(r"approvals\.propose(?:_on_device|_browser_send)?\(")


def _offered() -> dict[str, JsonObject]:
    return {tool["name"]: tool for toolset in TOOLSETS for tool in definitions(toolset)}


def test_only_the_tools_that_make_cards_take_a_heading() -> None:
    for name, tool in _offered().items():
        properties = tool["parameters"].get("properties", {})
        titles_a_card = makes_cards(name) or name == "AskUserQuestion"
        assert ("heading" in properties) == titles_a_card, name


def test_no_tool_takes_review_first() -> None:
    for name, tool in _offered().items():
        assert "review_first" not in tool["parameters"].get("properties", {}), name


def test_every_module_that_makes_a_card_has_its_tools_take_a_heading() -> None:
    tools = Path(atlas.tools.__file__).parent
    making = {path.stem for path in tools.glob("*.py") if _PROPOSES.search(path.read_text())}
    registered = registered_names()
    called_from = {
        "app_cards": "RunAppAction",
        "any_product": "RunGoogleMethod",
        "action_review": None,
    }
    for module in making:
        tool = called_from.get(module, "")
        if tool is None:
            continue
        names = [tool] if tool else [n for n in registered if _registered_in(n, tools / module)]
        assert names and any(makes_cards(name) for name in names), module


def _registered_in(name: str, module: Path) -> bool:
    text = module.with_suffix(".py").read_text()
    return f'"{name}"' in text and "register(" in text


@pytest.mark.anyio
async def test_the_heading_never_reaches_the_tool() -> None:
    given: list[JsonObject] = []

    def handler(args: JsonObject, _context: ToolContext) -> str:
        given.append(args)
        return json.dumps({"message": "ok"})

    register(
        "RunTestAction",
        {"description": "", "parameters": {"type": "object"}},
        handler,
        namespace="apps",
        step=("run", "a test action"),
        effects=Effects(makes_card=True),
    )
    try:
        with closing(connect()) as database:
            context = ToolContext(
                "s1", MemoryStore(), database, run_state=RunContext(tool_call_id="c1")
            )
            await dispatch(
                "RunTestAction",
                json.dumps({"method": "x", "heading": "Reply to Priya"}),
                context,
                offered={"RunTestAction"},
            )
    finally:
        unregister("RunTestAction")
    assert given == [{"method": "x"}]


def test_every_card_tool_takes_quiet_in_atlas_own_work_and_none_in_the_users() -> None:
    for toolset in TOOLSETS:
        for users_own in (False, True):
            for tool in definitions(toolset, users_own=users_own):
                properties = tool["parameters"].get("properties", {})
                if makes_cards(tool["name"]):
                    offered = not users_own and quiet_offered(tool["name"])
                    assert ("quiet" in properties) is offered, (tool["name"], users_own)
    assert "quiet" in _offered()["DraftExternalMessage"]["parameters"]["properties"]


@pytest.mark.anyio
async def test_quiet_never_reaches_the_tool_and_is_refused_outside_atlas_own_work() -> None:
    given: list[JsonObject] = []

    def handler(args: JsonObject, _context: ToolContext) -> str:
        given.append(args)
        return json.dumps({"message": "ok"})

    register(
        "RunTestAction",
        {"description": "", "parameters": {"type": "object"}},
        handler,
        namespace="apps",
        step=("run", "a test action"),
        effects=Effects(makes_card=True),
    )
    try:
        with closing(connect()) as database:
            context = ToolContext(
                "s1", MemoryStore(), database, run_state=RunContext(tool_call_id="c1")
            )
            refused = await dispatch(
                "RunTestAction",
                json.dumps({"method": "x", "quiet": "Left alone before."}),
                context,
                offered={"RunTestAction"},
            )
            ran = await dispatch(
                "RunTestAction",
                json.dumps({"method": "x", "quiet": "  "}),
                context,
                offered={"RunTestAction"},
            )
    finally:
        unregister("RunTestAction")
    assert "only for a card of work Atlas started itself" in refused.output
    assert ran.ok
    assert given == [{"method": "x"}]


def test_a_heading_naming_one_cards_figure_is_kept_only_on_that_card(
    database_in_memory: sqlite3.Connection,
) -> None:
    database, session = database_in_memory, uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="gpt-6-luna", now=NOW)
    asked = sessions.Message("user", "Renew Globex and book Initech's kickoff")
    sessions.add_message(database, session, asked, now=NOW)
    renewal, kickoff = (
        create_card(
            database,
            session_id=session,
            tool_call_id="c1",
            connection_id=None,
            account="sam@acme.com",
            kind="email.send",
            payload=payload,
            summary=summary,
            now=NOW,
        )
        for summary, payload in [
            ("Email to dana@globex.com: Renewal", {"body": "Renewal at $48,000 as agreed."}),
            ("Email to ana@initech.com: Kickoff", {"body": "Shall we start Monday?"}),
        ]
    )

    give_heading(
        ToolContext(session, MemoryStore(), database, run_state=RunContext(tool_call_id="c1")),
        "Renew at $48k",
    )

    headings = [find_card(database, card.id) for card in (renewal, kickoff)]
    assert [card.heading if card else None for card in headings] == ["Renew at $48k", None]
