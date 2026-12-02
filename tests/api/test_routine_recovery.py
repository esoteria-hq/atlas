"""Quiet read recovery and durable scheduling across engine restart, via authenticated sockets: a
passing failure of a routine that runs again by itself ends quiet, and only a repeat is shown."""

import time
from datetime import timedelta

import pytest
from fastapi import FastAPI

from atlas.api.app import create_app
from tests.api.loop_passes import notifications_of
from tests.api.rep_client import rep_client
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.task_waits import wait_for
from tests.api.test_automatic_routines import follow_up, waiting_to_retry
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_tavily import KEY, FakeTavily
from tests.waits import HANG_GUARD, until


def shown(rpc: Rpc) -> list[str]:
    return [card["id"] for card in rpc.call("execution.list")["cards"]]


def failed_after_retries(rpc: Rpc, clock: MovableClock, routine_id: str) -> str:
    """Run the routine while its watched page is down: it retries quietly, its card unseen, after
    5 and 10 seconds, then fails."""
    task_id = rpc.call("routine.run", {"routine_id": routine_id})["task_id"]
    wait_for(rpc, task_id, "waiting")
    assert task_id not in shown(rpc)
    clock.now += timedelta(seconds=6)
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = rpc.call("task.list", {"task_id": task_id})["tasks"][0]
        if task["updated_at"] > clock().timestamp() - 6 and task["status"] == "waiting":
            break
        time.sleep(0.01)
    assert task_id not in shown(rpc)
    clock.now += timedelta(seconds=11)
    wait_for(rpc, task_id, "failed")
    return task_id


def test_a_passing_source_failure_retries_quietly_and_a_repeat_shows_the_routine_stuck(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    clock: MovableClock,
    fake_tavily: FakeTavily,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TAVILY_API_KEY", KEY)
    url = "https://seller.example/price"
    routine = rpc.call(
        "routine.save",
        {
            "name": "Prices",
            "instruction": "Report delivered price reductions",
            "trigger": {
                "kind": "schedule",
                "cron": "0 9 * * *",
                "watches": [{"kind": "page", "url": url}],
            },
        },
    )["routine"]
    fake_tavily.page(url, "100 EUR including shipping")
    first = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    wait_for(rpc, first, "completed")
    fake_tavily.down = True

    failed = failed_after_retries(rpc, clock, routine["id"])

    time.sleep(0.5)
    assert rpc.call("execution.list")["cards"] == []
    assert notifications_of(failed) == 0
    runs = rpc.call("routine.list")["routines"][0]["runs"]
    assert sorted((r["id"], r["status"]) for r in runs) == sorted(
        [(first, "completed"), (failed, "failed")]
    )

    repeated = failed_after_retries(rpc, clock, routine["id"])

    # The repeat reaches the Coordinator, which shows the routine as stuck on Routines with Try
    # again; nothing comes to Approvals, and it runs again only once it is fixed.
    stuck = until(lambda: rpc.call("routine.list")["routines"][0]["stuck"])
    assert stuck["fix"] == "try_again"
    assert shown(rpc) == []
    assert notifications_of(repeated) == 0
    assert rpc.call("routine.run", {"routine_id": routine["id"]})["status"] == "off"
    fake_tavily.down = False
    assert rpc.call("routine.fix", {"routine_id": routine["id"]})["accepted"] is True
    until(lambda: len(rpc.call("routine.list")["routines"][0]["runs"]) == 4)
    newest = max(rpc.call("routine.list")["routines"][0]["runs"], key=lambda r: r["created_at"])
    wait_for(rpc, newest["id"], "completed")
    assert fake_openai.requests == []


def test_a_run_that_reached_the_model_and_failed_ends_quiet_however_often_it_repeats(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pipeline review",
            "instruction": "Review my pipeline for deals gone quiet. Tell me here.",
            "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
        },
    )["routine"]
    failed: list[str] = []
    for _ in range(3):
        fake_openai.reply(ToolCall("UpdateRoutine", {"action": "get", "id": routine["id"]}))
        fake_openai.fail(400, "failed")
        task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
        wait_for(rpc, task_id, "failed")
        failed.append(task_id)

    # Each failure is in routine memory for the next run to repair; none is a card.
    time.sleep(0.5)
    assert rpc.call("execution.list")["cards"] == []
    assert [notifications_of(task_id) for task_id in failed] == [0, 0, 0]


def test_retry_survives_engine_restart_and_stays_on_its_original_card(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    def app() -> FastAPI:
        return create_app(openai=fake_openai.client(), clock=clock, learn_your_voice=False)

    with rep_client(app()) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        creates(
            fake_openai,
            follow_up(
                clock, instruction="Remind me about invoice 123\nFinished when: Invoice paid"
            ),
        )
        fake_openai.reply("Check saved.")
        session = rpc.call("session.create")["session_id"]
        rpc.submit(session, "Resolve invoice 123; check back until it is paid.")
        saved = next(r for r in rpc.call("routine.list")["routines"] if r["automation"])
        task_id = waiting_to_retry(fake_openai, rpc, clock, saved["id"])
    fake_openai.reply(ToolCall("UpdateRoutineProgress", {"action": "update", "quiet": False}))
    fake_openai.reply("Invoice receipt verified.")
    clock.now += timedelta(seconds=6)
    with rep_client(app()) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        wait_for(rpc, task_id, "completed")
        assert len([r for r in rpc.call("routine.list")["routines"] if r["automation"]]) == 1
        assert rpc.call("execution.list")["cards"][0]["id"] == task_id
