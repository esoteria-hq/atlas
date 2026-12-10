"""GetDynamicTools hands over how to work a page or a screen with the browser and computer tools,
to the computerUse Subagent that drives them."""

import json
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.discovery_tools import get_dynamic_tools
from atlas.tools.registry import ToolContext, definitions, namespace_of, subagent_manifest
from atlas.tools.tool_context import CatalogContext
from tests.api.cloud_computers import name_cloud_computer


def _context(catalog: list[dict[str, Any]]) -> Iterator[ToolContext]:
    with closing(connect()) as database:
        yield ToolContext(
            "describe",
            MemoryStore(),
            database,
            catalog=CatalogContext(
                tool_catalog=catalog, offered=frozenset(tool["name"] for tool in catalog)
            ),
        )


@pytest.fixture
def chat() -> Iterator[ToolContext]:
    name_cloud_computer()
    yield from _context(definitions("chat"))


@pytest.fixture
def computer_use() -> Iterator[ToolContext]:
    name_cloud_computer()
    gives = subagent_manifest("computerUse").gives
    yield from _context([tool for tool in definitions("child") if tool["name"] in gives])


def _looked_up(name: str, context: ToolContext) -> dict[str, object]:
    return json.loads(
        get_dynamic_tools({"namespace": namespace_of(name), "toolName": name}, context)
    )


def _described(name: str, context: ToolContext) -> dict[str, object]:
    described = _looked_up(name, context)
    assert described["name"] == name
    return described


def test_browser_and_computer_tools_come_with_their_working_rules(
    computer_use: ToolContext,
) -> None:
    rules = {
        str(_described(name, computer_use).get("working_rules"))
        for name in ("ClickElement", "OpenUrl", "TypeIntoElement", "Computer")
    }

    assert len(rules) == 1
    assert "observ" in rules.pop().lower()


def test_other_tools_come_without_them(chat: ToolContext) -> None:
    assert "working_rules" not in _described("SearchEmailThreads", chat)
    assert "working_rules" not in _described("Shell", chat)


def test_browser_observe_states_the_rules_in_its_own_description(
    computer_use: ToolContext,
) -> None:
    described = _described("LocatePageTarget", computer_use)

    assert str(described["working_rules"]) in str(described["description"])


def test_the_chat_cannot_describe_a_tool_that_drives_the_browser(chat: ToolContext) -> None:
    described = _looked_up("ClickElement", chat)

    assert described["category"] == "not_permitted"
