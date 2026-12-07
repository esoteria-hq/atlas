"""User edits preserve temporary endings and paused same-goal cancellation through public saves."""

from datetime import timedelta

import pytest

from tests.api.atlas_goals import make_open_item_check
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc, RpcError
from tests.api.test_automatic_routines import follow_up, settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


def test_material_edit_keeps_a_temporary_watchs_deadline(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    ending = (clock() + timedelta(days=3)).timestamp()
    creates(fake_openai, follow_up(clock, schedule="0 9 * * *", at=None, ends_at=ending))
    fake_openai.reply("Temporary watch saved.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Watch invoice 123 for three days.")
    routine = rpc.call("routine.list")["routines"][0]
    changed = rpc.call(
        "routine.save",
        {
            "id": routine["id"],
            "name": "New invoice",
            "instruction": "Check invoice 456",
            "trigger": {
                "kind": "schedule",
                "cron": routine["trigger"]["cron"],
                "timezone": routine["timezone"],
            },
        },
    )["routine"]
    assert changed["ends_at"] == ending
    assert changed["automation"]["unbounded"] is False
    with pytest.raises(RpcError, match="end date"):
        rpc.call(
            "routine.save",
            {
                "id": changed["id"],
                "name": changed["name"],
                "instruction": changed["instruction"],
                "trigger": {"kind": "once", "at": ending + 86400, "timezone": changed["timezone"]},
            },
        )


def test_renaming_a_paused_child_keeps_its_origin_fence_and_parent_stop_link(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
) -> None:
    parent = rpc.call(
        "routine.save",
        {
            "name": "Invoices",
            "instruction": "Arrange invoice reminders",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    make_open_item_check(parent["id"])
    creates(fake_openai, follow_up(clock))
    fake_openai.reply("Reminder saved.")
    settled(rpc, rpc.call("routine.run", {"routine_id": parent["id"]})["task_id"])
    child = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
    rpc.call("routine.set", {"routine_id": parent["id"], "enabled": False})
    changed = rpc.call(
        "routine.save",
        {
            "id": child["id"],
            "name": "Renamed reminder",
            "instruction": child["instruction"],
            "trigger": {"kind": "once", "at": child["next_at"], "timezone": child["timezone"]},
        },
    )["routine"]
    assert changed["enabled"] is False
    assert changed["automation"]["origins"][0]["active"] is True
    rpc.call("routine.stop", {"routine_id": parent["id"]})
    stopped = next(r for r in rpc.call("routine.list")["routines"] if r["id"] == child["id"])
    assert stopped["automation"]["state"] == "stopped"
