"""`ReadUiMap`, called as a run calls it: a surface's rows, one row by its anchor or label, the
closest
row for an item the map doesn't have, and the valid ids for a surface it doesn't have, as Grok
Bot's UiMap answers."""

import asyncio
import json
from typing import Any

import pytest

from atlas.memory.store import MemoryStore
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, dispatch
from atlas.tools.toolsets import tools_in


def ask(**arguments: str) -> dict[str, Any]:
    with connect() as database:
        context = ToolContext("session-1", MemoryStore(), database)
        outcome = asyncio.run(
            dispatch("ReadUiMap", json.dumps(arguments), context, offered={"ReadUiMap"})
        )
    return json.loads(outcome.output)


def test_a_surface_answers_with_all_its_rows() -> None:
    vault = ask(surface="settings/vault")

    assert vault["surface"] == "settings/vault"
    assert vault["title"] == "Settings › Vault"
    assert [row["label"] for row in vault["rows"]] == ["Add a login", "Add an entry", "Remove"]
    assert vault["rows"][0]["link"] == "#atlas/settings/vault/add-login"
    assert "source" not in vault["rows"][0]


def test_one_row_by_its_anchor_or_its_label() -> None:
    by_anchor = ask(surface="routines", item="morning-brief")
    by_label = ask(surface="routines", item="morning brief")

    assert by_anchor["row"]["path"] == "Sidebar › Routines › Atlas's own › Morning brief"
    assert by_label["row"] == by_anchor["row"]
    assert "closest" not in by_anchor


def test_an_unknown_item_answers_with_the_closest_row_named_as_closest() -> None:
    found = ask(surface="routines", item="brief time")

    assert found["row"]["label"] == "Morning brief time"
    assert found["closest"] is True


def test_an_item_like_nothing_answers_with_the_whole_surface() -> None:
    found = ask(surface="settings/updates", item="zebra")

    assert [row["label"] for row in found["rows"]] == ["Check now"]
    assert "no row" in found["message"]


def test_an_unknown_surface_answers_with_the_valid_ids() -> None:
    found = ask(surface="settings/general")

    assert "error" in found
    assert "settings/vault" in found["surfaces"]
    assert "sidebar" in found["surfaces"]


@pytest.mark.parametrize("toolset", ["chat", "compose"])
def test_chat_and_compose_may_look_things_up(toolset: str) -> None:
    assert "ReadUiMap" in tools_in(toolset)
