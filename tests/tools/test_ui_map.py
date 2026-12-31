"""`ReadUiMap`, called as a run calls it."""

import asyncio
import json
from typing import Any

import pytest

from atlas import paths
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
    assert vault["title"] == "Settings › Privacy and vault › Vault"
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


def _hosted() -> None:
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text("profile: dana\n")


def test_a_self_hosted_atlas_has_no_billing_invite_sign_out_or_account_to_delete() -> None:
    assert ask(surface="settings/billing")["surfaces"] == ask(surface="nowhere")["surfaces"]
    assert "settings/billing" not in ask(surface="nowhere")["surfaces"]
    assert "settings/invite" not in ask(surface="nowhere")["surfaces"]
    account = [row["label"] for row in ask(surface="settings/account")["rows"]]
    assert "Sign out of Atlas" not in account and "Delete my account" not in account
    assert ask(surface="settings/account", item="sign out")["row"]["label"] != "Sign out of Atlas"
    settings = ask(surface="sidebar", item="settings")["row"]["about"]
    assert "Billing" not in settings and "Invite" not in settings
    model = ask(surface="settings/model")["about"]
    assert "included in the plan" not in model and "ChatGPT" in model
    assert all("hosted_only" not in row for row in ask(surface="settings/account")["rows"])


def test_a_hosted_atlas_keeps_its_plan_and_invite() -> None:
    _hosted()

    assert ask(surface="settings/billing")["rows"][1]["label"] == "Payment method"
    assert ask(surface="settings/invite")["title"] == "Settings › You › Invite"
    assert ask(surface="settings/account", item="sign-out")["row"]["label"] == "Sign out of Atlas"
    assert "Billing, Invite" in ask(surface="sidebar", item="settings")["row"]["about"]
    assert "included in the plan" in ask(surface="settings/model")["about"]
    assert "settings/search" not in ask(surface="nowhere")["surfaces"]
    assert ask(surface="settings/search")["surfaces"] == ask(surface="nowhere")["surfaces"]


def test_a_self_hosted_atlas_names_the_side_panes_browser_for_where_it_browses() -> None:
    row = ask(surface="side-pane", item="Atlas's browser")["row"]

    assert row["anchor"] == "screen"
    assert row["label"] == "Atlas's browser"
    assert row["path"] == "A chat › Atlas's browser › the side pane"
    assert "Open in a window" in row["about"]
    assert not any(key.startswith("self_hosted") for key in row)


def test_a_hosted_atlas_names_the_side_panes_screen_for_the_cloud_computer() -> None:
    _hosted()

    row = ask(surface="side-pane", item="screen")["row"]

    assert row["label"] == "Screen"
    assert row["path"] == "A chat › Cloud computer › the side pane"


def test_a_self_hosted_atlas_maps_settings_search() -> None:
    search = ask(surface="settings/search")

    assert search["title"] == "Settings › Models › Search"
    assert [row["label"] for row in search["rows"]] == ["Web search"]
    assert search["rows"][0]["link"] == "#atlas/settings/search"
    assert "Search" in ask(surface="sidebar", item="settings")["row"]["about"]
