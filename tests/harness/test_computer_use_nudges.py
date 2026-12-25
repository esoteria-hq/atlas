"""Computer-use reliability nudges: stuck-page click/reload nudges and slow third-party waits."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from atlas.browser_state import fingerprint
from atlas.config import ExecutionPolicy
from atlas.harness import subagent_prompt
from atlas.harness.loop_guards import LoopGuard
from atlas.store import sessions, tasks
from atlas.store.db import connect
from atlas.tools.registry import subagent_manifest


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as db:
        yield db


def _task(db: sqlite3.Connection, session_id: str = "s-cu") -> tasks.Task:
    sessions.create_session(db, session_id, source="chat", model="m", now=10.0)
    message_id = sessions.add_message(db, session_id, sessions.Message("user", "Go."), now=10.0)
    return tasks.begin(
        db,
        session_id=session_id,
        message_id=message_id,
        instruction="Drive the page.",
        trigger="chat",
        toolset="child",
        owner="atlas",
        now=10.0,
    )


def _page_output(url: str, snapshot: str) -> str:
    return json.dumps(
        {
            "url": url,
            "title": "Page",
            "snapshot": snapshot,
            "browser_state": fingerprint(url, "Page", snapshot, []),
        }
    )


def test_repeated_identical_clicks_on_unchanged_page_emit_stuck_click_nudge(
    database: sqlite3.Connection,
) -> None:
    guard = LoopGuard(database, _task(database, "s-click"), ExecutionPolicy())
    page = _page_output("https://app.example/form", '[12] button "Submit"')

    opened = guard.after("OpenUrl", json.dumps({"url": "https://app.example/form"}), page, ok=True)
    assert opened == ""
    assert guard.after("ClickElement", json.dumps({"ref": 12}), page, ok=True) == ""
    nudge = guard.after("ClickElement", json.dumps({"ref": 12}), page, ok=True)

    assert "identical clicks" in nudge.lower()
    assert "stop repeating" in nudge.lower()
    assert "different path" in nudge.lower() or "report blocked" in nudge.lower()


def test_repeated_identical_click_across_intervening_read_still_nudges_and_resets_on_progress(
    database: sqlite3.Connection,
) -> None:
    guard = LoopGuard(database, _task(database, "s-interleave"), ExecutionPolicy())
    page1 = _page_output("https://app.example/form", '[12] button "Submit"')
    page2 = _page_output("https://app.example/done", "Submitted!")

    guard.after("OpenUrl", json.dumps({"url": "https://app.example/form"}), page1, ok=True)
    assert guard.after("ClickElement", json.dumps({"ref": 12}), page1, ok=True) == ""
    assert guard.after("ReadPageElements", "{}", page1, ok=True) == ""
    nudge = guard.after("ClickElement", json.dumps({"ref": 12}), page1, ok=True)
    assert "identical clicks" in nudge.lower()

    assert guard.after("ClickElement", json.dumps({"ref": 12}), page2, ok=True) == ""
    assert guard.after("ClickElement", json.dumps({"ref": 12}), page2, ok=True) == ""


def test_different_clicks_on_unchanged_page_do_not_claim_identical_clicks(
    database: sqlite3.Connection,
) -> None:
    guard = LoopGuard(database, _task(database, "s-diff-clicks"), ExecutionPolicy())
    page = _page_output("https://app.example/form", '[12] button "A"\n[13] button "B"')

    guard.after("OpenUrl", json.dumps({"url": "https://app.example/form"}), page, ok=True)
    assert guard.after("ClickElement", json.dumps({"ref": 12}), page, ok=True) == ""
    note = guard.after("ClickElement", json.dumps({"ref": 13}), page, ok=True)

    assert "identical clicks" not in note.lower()
    assert "unchanged" in note.lower()


@pytest.mark.parametrize(
    ("calls", "expect_first_nudge"),
    [
        (
            [
                ("MoveInHistory", {"action": "refresh"}),
                ("MoveInHistory", {"action": "refresh"}),
            ],
            False,
        ),
        (
            [
                ("OpenUrl", {"url": "https://app.example/status"}),
                ("OpenUrl", {"url": "https://app.example/status"}),
            ],
            True,
        ),
        (
            [
                ("MoveInHistory", {"action": "refresh"}),
                ("OpenUrl", {"url": "https://app.example/status"}),
            ],
            False,
        ),
    ],
    ids=["refresh-twice", "open-same-url-twice", "refresh-then-reopen"],
)
def test_repeated_reloads_on_unchanged_page_emit_stuck_reload_nudge(
    database: sqlite3.Connection,
    calls: list[tuple[str, dict[str, str]]],
    expect_first_nudge: bool,
) -> None:
    session_id = f"s-reload-{int(expect_first_nudge)}-{calls[0][0]}"
    guard = LoopGuard(database, _task(database, session_id), ExecutionPolicy())
    page = _page_output("https://app.example/status", "Processing video...")

    guard.after("OpenUrl", json.dumps({"url": "https://app.example/status"}), page, ok=True)
    first_tool, first_args = calls[0]
    second_tool, second_args = calls[1]
    first_note = guard.after(first_tool, json.dumps(first_args), page, ok=True)
    if expect_first_nudge:
        assert "reload" in first_note.lower()
        assert "stop repeating" in first_note.lower()
        assert "report blocked" in first_note.lower()
    else:
        assert first_note == ""
    nudge = guard.after(second_tool, json.dumps(second_args), page, ok=True)

    assert "reload" in nudge.lower()
    assert "stop repeating" in nudge.lower()
    assert "report blocked" in nudge.lower()


def test_stuck_page_nudge_also_works_without_a_task(database: sqlite3.Connection) -> None:
    guard = LoopGuard(database, None, ExecutionPolicy())
    page = _page_output("https://app.example/form", '[5] button "Save"')

    guard.after("OpenUrl", json.dumps({"url": "https://app.example/form"}), page, ok=True)
    assert guard.after("ClickElement", json.dumps({"ref": 5}), page, ok=True) == ""
    nudge = guard.after("ClickElement", json.dumps({"ref": 5}), page, ok=True)

    assert "identical clicks" in nudge.lower()


def test_computer_use_prompt_routes_slow_third_party_waits_to_blocker_other() -> None:
    prompt = subagent_prompt.build(
        "computerUse",
        tool_names=subagent_manifest("computerUse").gives,
        assignment="Wait for the export to complete.",
        started_at=datetime(2026, 12, 24, 12, 0, tzinfo=UTC),
        zone=ZoneInfo("UTC"),
        user_name="Dana",
        cloud_computer=True,
    )

    assert "Blocker: other" in prompt
    assert "third-party" in prompt.lower()
    assert "processing" in prompt.lower()
    assert "export" in prompt.lower()
    assert "what the page showed" in prompt.lower()
