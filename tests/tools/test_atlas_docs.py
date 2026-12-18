"""`SearchAtlasDocs`, called as a run calls it, and its pre-refusal prompt rule."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from atlas.harness.prompt import build_system_prompt
from atlas.memory.store import MemoryStore
from atlas.store.connections import mark_needs_reconnect, save_connection
from atlas.store.db import connect
from atlas.tools.registry import ToolContext, capability_names, dispatch, kind_tools
from atlas.tools.toolsets import tools_in
from tests.harness.run_kinds import kind

NOW = 1_760_000_000.0
STARTED = datetime(2026, 11, 2, 9, 30, tzinfo=UTC)


def _ask(database: sqlite3.Connection, **arguments: Any) -> dict[str, Any]:
    context = ToolContext("session-1", MemoryStore(), database)
    outcome = asyncio.run(
        dispatch(
            "SearchAtlasDocs",
            json.dumps(arguments),
            context,
            offered={"SearchAtlasDocs"},
        )
    )
    return json.loads(outcome.output)


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        ("imessage", "imessage"),
        ("slack", "slack"),
        ("vault", "vault"),
        ("routines", "routines"),
    ],
)
def test_finds_builtin_capabilities_and_connectors(query: str, expected_id: str) -> None:
    with connect() as database:
        result = _ask(database, query=query)

    assert result["query"] == query
    ids = [entry["id"] for entry in result["matching_capabilities"]]
    assert expected_id in ids
    assert isinstance(result["guidance"], str) and result["guidance"]


def test_overlays_live_connector_states_from_sqlite() -> None:
    with connect() as database:
        save_connection(
            database,
            provider="slack",
            address="dana@acme.com",
            name="Dana",
            scopes=("channels:read",),
            now=NOW,
        )
        hubspot = save_connection(
            database,
            provider="hubspot",
            address="dana@acme.com",
            name="Dana",
            scopes=("crm.objects.contacts.read",),
            now=NOW,
        )
        mark_needs_reconnect(database, hubspot, "Token expired.", now=NOW + 10)

        slack_result = _ask(database, query="slack")
        hubspot_result = _ask(database, query="hubspot")
        notion_result = _ask(database, query="notion")
        unchecked = _ask(database, query="slack", include_connections=False)

    slack_entry = next(e for e in slack_result["matching_capabilities"] if e["id"] == "slack")
    hubspot_entry = next(e for e in hubspot_result["matching_capabilities"] if e["id"] == "hubspot")
    notion_entry = next(e for e in notion_result["matching_capabilities"] if e["id"] == "notion")
    unchecked_entry = next(e for e in unchecked["matching_capabilities"] if e["id"] == "slack")

    assert slack_entry["status"] == "connected"
    assert "connected" in slack_result["guidance"].lower()
    assert hubspot_entry["status"] == "needs_reconnect"
    assert "reconnect" in hubspot_result["guidance"].lower()
    assert notion_entry["status"] == "not_connected"
    assert "not connected" in notion_result["guidance"].lower()
    assert "status" not in unchecked_entry


def test_returns_matching_ui_map_surfaces_with_paths_and_links() -> None:
    with connect() as database:
        result = _ask(database, query="vault")

    surfaces = result["matching_surfaces"]
    assert surfaces
    vault_rows = [row for row in surfaces if row["surface"] == "settings/vault"]
    assert vault_rows
    first = vault_rows[0]
    assert set(first) >= {"surface", "label", "path", "about", "link"}
    assert str(first["link"]).startswith("#atlas/settings/vault")


def test_returns_bounded_doc_excerpts_and_degrades_when_docs_absent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from atlas.tools import atlas_docs

    with connect() as database:
        with_docs = _ask(database, query="routines")

    docs = with_docs["matching_docs"]
    assert docs
    for entry in docs:
        assert entry["path"].endswith(".md")
        assert entry["heading"]
        assert len(entry["excerpt"]) <= 240

    monkeypatch.setattr(atlas_docs, "_docs_guides_dir", lambda: tmp_path / "missing-guides")
    with connect() as database:
        without_docs = _ask(database, query="routines")

    assert without_docs["matching_docs"] == []
    assert without_docs["matching_capabilities"]


def test_handles_empty_and_unknown_queries_cleanly() -> None:
    with connect() as database:
        empty = _ask(database, query="   ")
        unknown = _ask(database, query="zxqjv-nonexistent-capability-999")

    assert empty["matching_capabilities"] == []
    assert empty["matching_surfaces"] == []
    assert empty["matching_docs"] == []
    assert empty["guidance"]

    assert unknown["query"] == "zxqjv-nonexistent-capability-999"
    assert unknown["matching_capabilities"] == []
    assert unknown["matching_surfaces"] == []
    assert unknown["matching_docs"] == []
    assert "no matching" in unknown["guidance"].lower()


@pytest.mark.parametrize("toolset", ["chat", "compose"])
def test_included_in_chat_and_compose_toolsets(toolset: str) -> None:
    assert "SearchAtlasDocs" in tools_in(toolset)


def test_pre_refusal_rule_is_in_chat_system_prompt() -> None:
    tools, catalog = kind_tools(kind("chat"))
    prompt = build_system_prompt(
        kind=kind("chat"),
        trigger="chat",
        model="gpt-6-luna",
        started_at=STARTED,
        zone=ZoneInfo("Europe/Berlin"),
        tool_names=capability_names(tools, catalog),
    )

    assert "SearchAtlasDocs" in prompt
    assert (
        "Before telling the user Atlas cannot do something or lacks a connector or feature, "
        "call SearchAtlasDocs" in prompt
    )
