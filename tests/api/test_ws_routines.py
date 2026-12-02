"""Scheduled routines submit durable tasks through the public engine API."""

import time

import pytest

from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD


def test_routine_run_now_deduplicates_and_keeps_its_task_result(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    hold = Hold()
    fake_openai.reply(
        ToolCall("CallDynamicTool", {"namespace": "atlas", "toolName": "rolodex_deals"})
    )
    fake_openai.reply(hold, "Three quiet deals.")
    saved = rpc.call(
        "routine.save",
        {
            "name": "Quiet deals",
            "instruction": "Research quiet deals",
            "trigger": {"kind": "schedule", "cron": "0 8 * * 1-5", "timezone": "Asia/Kolkata"},
        },
    )
    routine_id = saved["routine"]["id"]
    first = rpc.call("routine.run", {"routine_id": routine_id})
    hold.wait_reached()
    second = rpc.call("routine.run", {"routine_id": routine_id})
    assert first["status"] == "started"
    assert second["status"] == "running"
    assert first["task_id"] == second["task_id"]
    hold.release()
    listed = rpc.call("routine.list")["routines"]
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        listed = rpc.call("routine.list")["routines"]
        if listed[0]["runs"][0]["status"] == "completed":
            break
        time.sleep(0.02)
    assert listed[0]["runs"][0]["result"] == "Three quiet deals."
    assert listed[0]["next_at"] > clock().timestamp()
    assert "GetDynamicTools" in {tool["name"] for tool in fake_openai.requests[0]["tools"]}
    assert "rolodex_deals" not in {tool["name"] for tool in fake_openai.requests[0]["tools"]}


def test_deleting_a_routine_stops_its_active_task(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    hold = Hold()
    fake_openai.reply(hold, "Never completed")
    saved = rpc.call(
        "routine.save",
        {
            "name": "Research",
            "instruction": "Research Acme",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "Asia/Kolkata"},
        },
    )["routine"]
    started = rpc.call("routine.run", {"routine_id": saved["id"]})
    hold.wait_reached()
    assert rpc.call("routine.delete", {"routine_id": saved["id"]})["accepted"]
    task = next(task for task in rpc.call("task.list")["tasks"] if task["id"] == started["task_id"])
    assert task["status"] == "stopped"
    assert task["stop_requested"] is True
    assert rpc.call("routine.restore", {"routine_id": saved["id"]})["accepted"]
    hold.release()
    task = next(task for task in rpc.call("task.list")["tasks"] if task["id"] == started["task_id"])
    assert task["status"] == "stopped"
    assert task["stop_requested"] is True
    [restored] = rpc.call("routine.list")["routines"]
    assert restored["enabled"] is True
    assert restored["next_at"] == saved["next_at"]


@pytest.mark.parametrize("enabled", [True, False])
def test_undo_delete_keeps_the_routines_previous_switch_and_next_run(
    rpc: Rpc, enabled: bool
) -> None:
    saved = rpc.call(
        "routine.save",
        {
            "name": "Market read",
            "instruction": "Write one line on the market",
            "trigger": {"kind": "schedule", "cron": "0 7 * * 1"},
            "enabled": enabled,
        },
    )["routine"]
    assert rpc.call("routine.delete", {"routine_id": saved["id"]})["accepted"]
    assert rpc.call("routine.list")["routines"] == []
    assert rpc.call("routine.restore", {"routine_id": saved["id"]})["accepted"]
    [restored] = rpc.call("routine.list")["routines"]
    assert restored["enabled"] is enabled
    assert restored["next_at"] == saved["next_at"]
    assert restored["ended"] is None


def test_nonexistent_dst_wall_time_is_skipped(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    from datetime import UTC, datetime

    clock.now = datetime(2026, 3, 8, 5, 0, tzinfo=UTC)
    saved = rpc.call(
        "routine.save",
        {
            "name": "Morning",
            "instruction": "Research Acme",
            "trigger": {"kind": "schedule", "cron": "30 2 * * *", "timezone": "America/New_York"},
        },
    )["routine"]
    assert saved["next_at"] == datetime(2026, 3, 9, 6, 30, tzinfo=UTC).timestamp()


def test_event_ingress_deduplicates_and_uses_the_standing_instruction(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
) -> None:
    finished = Hold()
    fake_openai.reply(finished, "Found a renewal.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Renewal",
            "instruction": "Research the account mentioned in the event",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "timezone": "UTC"},
        },
    )["routine"]
    event = {
        "routine_id": routine["id"],
        "event_id": "crm-change-123",
        "payload": {"account": "Acme"},
    }
    first = rpc.call("event.ingest", event)
    finished.wait_reached()
    duplicate = rpc.call("event.ingest", event)
    assert duplicate["task_id"] == first["task_id"]
    assert duplicate["status"] == "deduplicated"
    assert len(fake_openai.requests) == 1
    assert "Acme" in str(fake_openai.requests[0])
    finished.release()
