"""Routine run/failure counts, delivery muting, pause/delete reasons and check_script pre-checks."""

from contextlib import closing
from typing import cast

import pytest

from atlas.store.db import connect
from tests.api.atlas_goals import make_open_item_check
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.model_calls import deciding
from tests.api.routine_tool_calls import READ_THE_SKILL
from tests.api.rpc import Json, Rpc, RpcError
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until


def _wait_settled(rpc: Rpc, task_id: str) -> Json:
    def settled() -> Json | None:
        task = rpc.call("task.list", {"task_id": task_id})["tasks"][0]
        if task["status"] in {"completed", "failed", "waiting", "stopped"} and not deciding():
            return cast(Json, task)
        return None

    return cast(Json, until(settled))


def _chat(rpc: Rpc, words: str) -> str:
    session = str(rpc.call("session.create")["session_id"])
    rpc.submit(session, words)
    return session


def test_run_counts_and_failed_run_reason_surface_in_routine_list(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer, rpc: Rpc
) -> None:
    name_cloud_computer()
    script = "check_metrics.sh"
    fake_cloud_computer.command(script, exit_code=0, output="cpu=92%")
    fake_openai.reply("CPU crossed 90%.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Metrics check",
            "instruction": "Report metrics spikes",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *", "check_script": script},
        },
    )["routine"]

    ok_task = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert _wait_settled(rpc, ok_task)["status"] == "completed"

    fake_cloud_computer.command(script, exit_code=2, output="auth token expired")
    failed_task = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    settled_fail = _wait_settled(rpc, failed_task)
    assert settled_fail["status"] == "failed"

    with closing(connect()) as db:
        db.execute(
            "INSERT INTO expired_routine_runs VALUES (?, ?, 'failed', ?, 'Old timeout')",
            ("expired-fail-1", routine["id"], 1700000000.0),
        )
        db.execute(
            "INSERT INTO expired_routine_runs VALUES (?, ?, 'completed', ?, 'Old ok')",
            ("expired-ok-1", routine["id"], 1700000001.0),
        )

    [listed] = rpc.call("routine.list")["routines"]
    assert listed["run_count"] == 4
    assert listed["failure_count"] == 2
    assert (
        "Pre-check script failed (exit 2): auth token expired"
        in (listed["run_words"][failed_task]["text"])
    )


def test_muted_routine_suppresses_normal_home_cards_but_keeps_history_and_alerts_waits(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Inbox summary",
            "instruction": "Summarize new emails",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    muted_view = rpc.call("routine.mute", {"routine_id": routine["id"], "muted": True})
    assert muted_view["muted"] is True
    assert muted_view["enabled"] is True

    fake_openai.reply("Three new updates arrived.")
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert _wait_settled(rpc, task_id)["status"] == "completed"
    assert rpc.call("execution.list")["cards"] == []
    [listed] = rpc.call("routine.list")["routines"]
    assert listed["muted"] is True
    assert listed["run_count"] == 1
    assert listed["runs"][0]["result"] == "Three new updates arrived."

    make_open_item_check(routine["id"])
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {"questions": [{"question": "Which region should I check?", "options": ["US", "EU"]}]},
        )
    )
    waiting_task = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    assert _wait_settled(rpc, waiting_task)["status"] == "waiting"
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    assert cards[0]["id"] == waiting_task


def test_update_routine_tool_mutes_unmutes_and_records_stop_reason(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Daily pulse",
            "instruction": "Check daily pulse",
            "trigger": {"kind": "schedule", "cron": "0 8 * * *"},
        },
    )["routine"]

    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "mute", "id": routine["id"]}))
    fake_openai.reply("Muted Daily pulse.")
    _chat(rpc, "Mute Daily pulse")
    [after_mute] = rpc.call("routine.list")["routines"]
    assert after_mute["muted"] is True
    assert after_mute["enabled"] is True

    fake_openai.reply(ToolCall("UpdateRoutine", {"action": "unmute", "id": routine["id"]}))
    fake_openai.reply("Unmuted Daily pulse.")
    _chat(rpc, "Unmute Daily pulse")
    [after_unmute] = rpc.call("routine.list")["routines"]
    assert after_unmute["muted"] is False

    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "pause",
                "id": routine["id"],
                "stop_reason": "recurring_auth_failure",
                "stop_note": "Gmail sign-in expired twice",
            },
        )
    )
    fake_openai.reply("Paused Daily pulse.")
    _chat(rpc, "Pause Daily pulse because auth keeps failing")
    [after_pause] = rpc.call("routine.list")["routines"]
    assert after_pause["enabled"] is False
    assert after_pause["stop_reason"] == "recurring_auth_failure"
    assert after_pause["stop_note"] == "Gmail sign-in expired twice"


def test_pause_and_delete_stop_reason_persisted_and_cleared_on_resume_or_restore(
    rpc: Rpc,
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Deal watch",
            "instruction": "Watch deals",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1-5"},
        },
    )["routine"]
    rid = routine["id"]

    assert rpc.call(
        "routine.set",
        {
            "routine_id": rid,
            "enabled": False,
            "stop_reason": "too_noisy",
            "stop_note": "Sent too many cards",
        },
    )["accepted"]
    [paused] = rpc.call("routine.list")["routines"]
    assert paused["enabled"] is False
    assert paused["stop_reason"] == "too_noisy"
    assert paused["stop_note"] == "Sent too many cards"

    assert rpc.call("routine.set", {"routine_id": rid, "enabled": True})["accepted"]
    [resumed] = rpc.call("routine.list")["routines"]
    assert resumed["enabled"] is True
    assert resumed["stop_reason"] is None
    assert resumed["stop_note"] is None

    assert rpc.call(
        "routine.delete",
        {"routine_id": rid, "stop_reason": "replaced", "stop_note": "Merged into weekly digest"},
    )["accepted"]
    [deleted] = rpc.call("routine.list", {"include_deleted": True})["routines"]
    assert deleted["deleted"] is True
    assert deleted["stop_reason"] == "replaced"
    assert deleted["stop_note"] == "Merged into weekly digest"

    assert rpc.call("routine.restore", {"routine_id": rid})["accepted"]
    [restored] = rpc.call("routine.list")["routines"]
    assert restored["deleted"] is False
    assert restored["stop_reason"] is None
    assert restored["stop_note"] is None


def test_check_script_empty_output_skips_model_call_quietly(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer, rpc: Rpc
) -> None:
    name_cloud_computer()
    script = "python3 check_orders.py"
    fake_cloud_computer.command(script, exit_code=0, output="   \n")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Order watcher",
            "instruction": "Alert on stuck orders",
            "trigger": {"kind": "schedule", "cron": "0 * * * *", "check_script": script},
        },
    )["routine"]

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    settled = _wait_settled(rpc, task_id)
    assert settled["status"] == "completed"
    assert "skipped" in settled["result"].lower()
    assert fake_openai.requests == []
    assert rpc.call("execution.list")["cards"] == []
    [listed] = rpc.call("routine.list")["routines"]
    assert listed["checks"][0]["outcome"] == "quiet"


def test_check_script_output_wakes_model_with_script_output_tag(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer, rpc: Rpc
) -> None:
    name_cloud_computer()
    script = "python3 check_queue.py"
    fake_cloud_computer.command(script, exit_code=0, output="ALERT: 5 jobs stuck\n")
    fake_openai.reply("5 jobs are stuck in the queue.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "Queue watcher",
            "instruction": "Summarize stuck jobs",
            "trigger": {"kind": "schedule", "cron": "0 * * * *", "check_script": script},
        },
    )["routine"]

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    settled = _wait_settled(rpc, task_id)
    assert settled["status"] == "completed"
    assert settled["result"] == "5 jobs are stuck in the queue."
    assert len(fake_openai.requests) == 1
    assert any(
        "<script_output>\nALERT: 5 jobs stuck\n</script_output>" in str(part.get("content", ""))
        for part in fake_openai.requests[0]["input"]
    )


def test_check_script_nonzero_exit_and_timeout_fail_without_waking_model(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer, rpc: Rpc
) -> None:
    name_cloud_computer()
    script = "python3 flaky_check.py"
    routine = rpc.call(
        "routine.save",
        {
            "name": "Flaky check",
            "instruction": "Report anomalies",
            "trigger": {"kind": "schedule", "cron": "0 * * * *", "check_script": script},
        },
    )["routine"]

    fake_cloud_computer.command(script, exit_code=1, output="connection refused")
    task_exit = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    settled_exit = _wait_settled(rpc, task_exit)
    assert settled_exit["status"] == "failed"
    assert "Pre-check script failed (exit 1): connection refused" in settled_exit["result"]
    assert fake_openai.requests == []

    fake_cloud_computer.command(script, exit_code=None, output="", timed_out=True)
    task_timeout = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    settled_timeout = _wait_settled(rpc, task_timeout)
    assert settled_timeout["status"] == "failed"
    assert "timed out" in settled_timeout["result"].lower()
    assert fake_openai.requests == []

    [listed] = rpc.call("routine.list")["routines"]
    assert listed["run_count"] == 2
    assert listed["failure_count"] == 2


def test_check_script_readiness_refuses_without_cloud_computer_and_allows_clear(
    fake_openai: FakeOpenAI, fake_cloud_computer: FakeCloudComputer, rpc: Rpc
) -> None:
    name_atlas_chrome()
    with pytest.raises(RpcError) as refused:
        rpc.call(
            "routine.save",
            {
                "name": "Needs cloud computer",
                "instruction": "Check local status",
                "trigger": {
                    "kind": "schedule",
                    "cron": "0 9 * * *",
                    "check_script": "echo hi",
                },
            },
        )
    assert "cloud computer" in refused.value.message.lower()

    name_cloud_computer()
    fake_cloud_computer.command("echo ok", exit_code=0, output="")
    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {
                "action": "create",
                "name": "Scripted check",
                "prompt": "Report when echo ok returns output.",
                "description": "Checks status before waking Atlas.",
                "schedule": "0 9 * * *",
                "check_script": "echo ok",
            },
        )
    )
    fake_openai.reply("Saved Scripted check.")
    _chat(rpc, "Set up Scripted check")
    [created] = rpc.call("routine.list")["routines"]
    assert created["trigger"]["check_script"] == "echo ok"

    fake_openai.reply(READ_THE_SKILL)
    fake_openai.reply(
        ToolCall(
            "UpdateRoutine",
            {"action": "update", "id": created["id"], "check_script": ""},
        )
    )
    fake_openai.reply("Cleared pre-check script.")
    _chat(rpc, "Remove the pre-check script from Scripted check")
    [cleared] = rpc.call("routine.list")["routines"]
    assert cleared["trigger"].get("check_script") is None
