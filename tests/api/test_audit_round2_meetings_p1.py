"""Red-first tests for Round-2 Group 3 engine P1s (P1.12, P1.17, P1.18)."""

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest

from atlas import paths
from atlas.api import brief_delivery, meeting_notes
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.store import approvals, brief_notes, connections, frozen_prompts, routines, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session
from atlas.tools import write_up_crm
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import RunContext
from tests.fakes.clock import MovableClock

NOW = 1_794_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_p1_12_missed_morning_brief_after_overnight_sleep_creates_stuck_card(
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.config_file().write_text("timezone: UTC\nbriefs:\n  morning_time: '08:00'\n")
    routines.save(
        database,
        routine_id="brief:morning",
        name="Morning brief",
        instruction="Morning brief",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
    )
    admitted: list[dict[str, Any]] = []

    def fake_admit(
        _agent: Agent,
        _db: sqlite3.Connection,
        kind: str,
        _now: datetime,
        **kwargs: Any,
    ) -> None:
        admitted.append({"kind": kind, **kwargs})

    monkeypatch.setattr(brief_delivery, "admit", fake_admit)
    agent = cast(Agent, object())

    # Day 1 at 11:00 UTC (after Day 1's 08:00-09:00 window): first day should not alarm,
    # AND must arm Day 2's slot so overnight sleep past Day 2's window is caught!
    day1_late = datetime(2026, 12, 8, 11, 0, tzinfo=UTC)
    brief_delivery.morning(agent, database, day1_late)
    assert admitted == []

    # Laptop sleeps overnight and wakes Day 2 at 10:30 UTC (past 08:00 + 1h window).
    day2_late = datetime(2026, 12, 9, 10, 30, tzinfo=UTC)
    brief_delivery.morning(agent, database, day2_late)
    assert len(admitted) == 1
    assert admitted[0]["occurrence"] == "day:2026-12-09"
    assert admitted[0].get("stuck"), "Expected a Try-again stuck card for missed morning brief"


def test_p1_17_write_up_crm_duplicate_guard_catches_edit_crm_record(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "brief-1", source="job", model="gpt-6-luna", now=NOW)
    msg_id = add_message(database, "brief-1", Message("user", "Write up call"), now=NOW)
    task = tasks.begin(
        database,
        session_id="brief-1",
        message_id=msg_id,
        instruction="Write up call",
        trigger="brief",
        toolset="brief",
        owner="test",
        now=NOW,
    )
    frozen_prompts.freeze_tools(
        database,
        "brief-1",
        [{"type": "function", "name": "EditCrmRecord", "parameters": {}}],
    )
    brief_notes.set_updates_crm(database, True, now=NOW)

    # First write-up proposed a pending crm.change card for alice@acme.test.
    approvals.create_card(
        database,
        session_id="brief-1",
        tool_call_id="call-crm-1",
        connection_id="conn-hs",
        account="dana@acme.test",
        kind="crm.change",
        payload={
            "crm": "HubSpot",
            "subject": "person",
            "subject_id": "people/alice.md",
            "name": "Alice (alice@acme.test)",
            "changes": {"title": "VP Sales"},
        },
        summary="Update Alice in HubSpot",
        now=NOW,
    )

    ctx = cast(
        ToolContext,
        type("_Ctx", (), {"database": database, "run_state": RunContext(task=task)})(),
    )
    reason = write_up_crm.refusal(
        "EditCrmRecord",
        {"record": "alice@acme.test", "changes": {"title": "SVP Sales"}},
        ctx,
    )
    assert reason is not None
    assert "alice@acme.test" in reason


def test_p1_18_failing_meeting_notes_app_does_not_abort_other_apps_or_burn_window(
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths.config_file().write_text("timezone: UTC\n")
    routines.save(
        database,
        routine_id="brief:post",
        name="Post-meeting brief",
        instruction="Post-meeting brief",
        schedule=None,
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=NOW,
    )
    connections.save_connection(
        database,
        provider="google",
        address="dana@acme.test",
        name="Dana",
        scopes=("calendar",),
        now=NOW,
    )
    brief_notes.set_meetings(database, "post", "external", now=NOW)
    meeting_end = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    meeting = brief_delivery.Meeting(
        id="mtg-1",
        title="Acme Sync",
        start=meeting_end - timedelta(minutes=30),
        end=meeting_end,
        attendees=["bob@customer.test"],
        all_day=False,
        declined=False,
        connection_id="conn-cal",
    )

    class _App:
        def __init__(self, app_id: str, name: str) -> None:
            self.id = app_id
            self.name = name

    bad_app = _App("granola", "Granola")
    good_app = _App("fathom", "Fathom")
    called_apps: list[str] = []
    written_from: list[str] = []

    def fake_connected(_db: sqlite3.Connection) -> list[_App]:
        return [bad_app, good_app]

    async def fake_listed(
        _db: Any, _providers: Any, app: _App, *_args: Any
    ) -> list[dict[str, str]]:
        called_apps.append(app.id)
        if app.id == "granola":
            raise ProviderError("failed", "Granola 503", status=503)
        return [{"title": "Acme Sync"}]

    def fake_entries(ans: list[dict[str, str]]) -> list[dict[str, str]]:
        return ans

    def fake_find(*_args: Any) -> str:
        return "notes"

    def fake_write_up(_a: Any, _d: Any, _m: Any, app: _App, _n: Any) -> None:
        written_from.append(app.id)

    monkeypatch.setattr(meeting_notes, "connected", fake_connected)
    monkeypatch.setattr(meeting_notes, "listed", fake_listed)
    monkeypatch.setattr(meeting_notes, "entries", fake_entries)
    monkeypatch.setattr(meeting_notes, "find", fake_find)
    monkeypatch.setattr(brief_delivery, "_write_up_from_notes", fake_write_up)

    watcher = brief_delivery._Notes()  # pyright: ignore[reportPrivateUsage] - tests notes polling isolation
    using = Using(database, Providers(), MovableClock(meeting_end + timedelta(minutes=6)))
    asyncio.run(
        watcher.read(
            cast(Agent, object()),
            database,
            using,
            meeting_end + timedelta(minutes=6),
            [meeting],
        )
    )

    assert called_apps == ["granola", "fathom"]
    assert written_from == ["fathom"]
