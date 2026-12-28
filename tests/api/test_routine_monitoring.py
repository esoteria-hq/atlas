"""Routine pre-check preparation when watches and check_script are combined."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.api import routine_monitoring
from atlas.store import routine_memory, sessions, tasks
from atlas.store.db import connect, transaction
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_tavily import FakeTavily

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 10, 9, 15, 0, tzinfo=UTC)
PAGE_URL = "https://acme.example/status"
SCRIPT = "echo 'new incident'"


def _seed_combined_routine(
    database: sqlite3.Connection,
    *,
    routine_id: str = "r-combined",
    scope: str = "scope-v1",
    handled_snapshot: str | None = "All systems operational",
) -> tasks.Task:
    now = NOW.timestamp()
    definition = {
        "trigger": {
            "kind": "schedule",
            "cron": "0 * * * *",
            "watches": [{"kind": "page", "url": PAGE_URL}],
            "check_script": SCRIPT,
        }
    }
    session_id = f"sess-{routine_id}"
    with transaction(database):
        sessions.create_session(database, session_id, source="job", model="gpt-5", now=now)
        msg_id = sessions.add_message(
            database, session_id, sessions.Message("user", "Check status"), now=now
        )
        database.execute(
            "INSERT INTO routines(id, name, instruction, schedule, timezone, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?)",
            (routine_id, "Status check", "Summarize incidents", "0 * * * *", "UTC", now),
        )
        routine_memory.ensure(database, routine_id, scope)
        if handled_snapshot is not None:
            database.execute(
                "UPDATE routine_memory SET handled_snapshot=? WHERE routine_id=?",
                (handled_snapshot, routine_id),
            )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=msg_id,
        instruction="Summarize incidents",
        trigger="job",
        toolset="routine",
        owner="worker-1",
        now=now,
    )
    with transaction(database):
        database.execute(
            "INSERT INTO execution_cards(task_id, routine_id, title, scheduled_at, "
            "definition_json, memory_scope) VALUES(?, ?, ?, ?, ?, ?)",
            (task.id, routine_id, "Status check", now, json.dumps(definition), scope),
        )
        database.execute("INSERT INTO routine_progress(task_id) VALUES(?)", (task.id,))
    return task


async def test_scope_change_with_watch_and_script_fails_without_script_message() -> None:
    clock = MovableClock(NOW)
    web = FakeTavily()
    web.page(PAGE_URL, "All systems operational")
    computer = FakeCloudComputer()
    computer.command(SCRIPT, exit_code=0, output="new incident")

    with closing(connect()) as database:
        task = _seed_combined_routine(database, scope="scope-v1")

        def change_scope() -> None:
            with transaction(database):
                routine_memory.ensure(database, "r-combined", "scope-v2")

        web.responding = change_scope

        ready = await routine_monitoring.prepare(
            database, task, web.client(clock), clock, computer=computer.client()
        )

        stored_task = tasks.find(database, task.id)
        messages = sessions.display_history(database, task.session_id)

    assert ready is False
    assert stored_task is not None and stored_task.status == "failed"
    assert not any("<script_output>" in msg.content for msg in messages)


async def test_quiet_watch_with_script_output_still_wakes_and_records_script_message() -> None:
    clock = MovableClock(NOW)
    web = FakeTavily()
    web.page(PAGE_URL, "All systems operational")
    computer = FakeCloudComputer()
    computer.command(SCRIPT, exit_code=0, output="new incident")

    with closing(connect()) as database:
        task = _seed_combined_routine(database, routine_id="r-quiet", scope="scope-v1")

        ready = await routine_monitoring.prepare(
            database, task, web.client(clock), clock, computer=computer.client()
        )

        stored_task = tasks.find(database, task.id)
        messages = sessions.display_history(database, task.session_id)

    assert ready is True
    assert stored_task is not None and stored_task.status == "running"
    assert any("<script_output>\nnew incident\n</script_output>" in msg.content for msg in messages)
