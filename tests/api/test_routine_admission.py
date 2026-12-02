"""Routine admission keeps each routine to its own room: a burst of changes for one routine joins
its next run instead of filling the shared queue, and a stuck run is found however many
occurrences were skipped behind it (`.scratch/routines-rework/issues/01-busy-routine-cannot-block-
others.md`, `02-stuck-runs-never-missed.md`)."""

import re
import time
from contextlib import closing
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atlas.store.db import connect
from tests.api.event_routine_cases import event_routine, warm
from tests.api.rpc import Json, Rpc
from tests.api.test_slack_events import deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options():
    return {"observe_sources": True}


def _routine(rpc: Rpc, routine_id: str) -> Json:
    return next(r for r in rpc.call("routine.list")["routines"] if r["id"] == routine_id)


def _moved_on(rpc: Rpc, routine_id: str, clock: MovableClock) -> Json:
    """The routine once its occurrence at the clock's time was handled."""
    deadline = time.monotonic() + HANG_GUARD
    while (routine := _routine(rpc, routine_id))["next_at"] <= clock().timestamp():
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return routine


def test_a_stuck_run_holds_off_new_runs_however_many_occurrences_were_skipped(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    stuck = Hold()
    fake_openai.reply(stuck, "Never finished.")
    saved = rpc.call(
        "routine.save",
        {
            "name": "Inbox sweep",
            "instruction": "Look over the inbox for anything new from customers",
            "trigger": {"kind": "schedule", "cron": "*/5 * * * *", "timezone": "UTC"},
        },
    )["routine"]
    clock.now += timedelta(minutes=5)
    stuck.wait_reached()
    routine = _moved_on(rpc, saved["id"], clock)
    [first] = routine["runs"]

    for _ in range(61):
        clock.now += timedelta(minutes=5)
        routine = _moved_on(rpc, saved["id"], clock)

    runs: list[Json] = routine["runs"]
    assert [(run["id"], run["status"]) for run in runs] == [(first["id"], "running")]
    assert len(fake_openai.requests) == 1
    # The skips are still reported on the routine, newest first, and none raises a missed card.
    skipped: list[Json] = routine["skipped"]
    assert skipped
    assert {item["reason"] for item in skipped} == {"The previous occurrence is still active."}
    assert skipped[0]["at"] == clock().timestamp()
    assert not [c for c in rpc.call("execution.list")["cards"] if c["title"].endswith("didn't run")]
    stuck.release()


def _burst() -> list[tuple[int, str | None]]:
    """Whether each change of the burst was admitted, and to which run."""
    with closing(connect()) as database:
        return database.execute(
            "SELECT admitted,task_id FROM proactive_observations "
            "WHERE source='slack.thread' AND version LIKE 'Burst%'"
        ).fetchall()


def _invoice_requests(fake: FakeOpenAI) -> list[str]:
    return [str(body["input"]) for body in fake.requests if "Prepare only Invoice" in str(body)]


def test_a_burst_of_changes_for_one_routine_joins_its_next_run_and_leaves_room_for_others(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    invoice = event_routine(rpc, account, "Invoice")
    digest = rpc.call(
        "routine.save",
        {
            "name": "Pipeline digest",
            "instruction": "Write the hourly pipeline digest",
            "trigger": {"kind": "schedule", "cron": "0 * * * *", "timezone": "UTC"},
        },
    )["routine"]
    first = Hold()
    fake_openai.reply(first, "The first change was handled quietly.")
    assert deliver(browser, clock, payload("First")).status_code == 202
    first.wait_reached()

    for number in range(200):
        assert deliver(browser, clock, payload(f"Burst{number}")).status_code == 202
    deadline = time.monotonic() + HANG_GUARD
    while len(burst := _burst()) < 200 or not all(admitted for admitted, _ in burst):
        assert time.monotonic() < deadline, sum(admitted for admitted, _ in burst)
        time.sleep(0.1)

    # One run at work and one waiting, which every change of the burst joined.
    waiting, running = _routine(rpc, invoice["id"])["runs"]
    assert (waiting["status"], running["status"]) == ("ready", "running")
    assert {task_id for _, task_id in burst} == {waiting["id"]}

    fake_openai.reply(
        "Nothing new for the digest.",
        when=lambda body: "Write the hourly pipeline digest" in str(body),
    )
    clock.now += timedelta(hours=1)
    _moved_on(rpc, digest["id"], clock)
    deadline = time.monotonic() + HANG_GUARD
    while not [b for b in fake_openai.requests if "Write the hourly pipeline digest" in str(b)]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    ran = _routine(rpc, digest["id"])
    assert ran["skipped"] == [] and len(ran["runs"]) == 1
    assert not [c for c in rpc.call("execution.list")["cards"] if c["title"].endswith("didn't run")]
    # Runs of one routine never overlap: the waiting run hasn't called the model while the first
    # is at work.
    assert len(_invoice_requests(fake_openai)) == 1

    fake_openai.reply("Every change in the burst was handled quietly.")
    first.release()
    deadline = time.monotonic() + HANG_GUARD
    while len(_invoice_requests(fake_openai)) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    opening = _invoice_requests(fake_openai)[1]
    listed = set(re.findall(r"version (Burst\d+)", opening))
    [more] = re.findall(r"(\d+) more changes", opening)
    assert listed and int(more) > 0
    assert len(listed) + int(more) == 200


def test_a_change_soon_after_a_run_started_waits_until_5_minutes_after_that_start(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    invoice = event_routine(rpc, account, "Invoice")
    fake_openai.reply("The first change was handled quietly.")
    assert deliver(browser, clock, payload("First")).status_code == 202
    deadline = time.monotonic() + HANG_GUARD
    while [run["status"] for run in _routine(rpc, invoice["id"])["runs"]] != ["completed"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)

    clock.now += timedelta(minutes=1)
    fake_openai.reply("The second change was handled quietly.")
    assert deliver(browser, clock, payload("Second")).status_code == 202
    deadline = time.monotonic() + HANG_GUARD
    while len(_routine(rpc, invoice["id"])["runs"]) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    time.sleep(1)
    # Admitted, it waits to begin: runs of one routine start at least 5 minutes apart.
    assert _routine(rpc, invoice["id"])["runs"][0]["status"] == "ready"
    assert len(_invoice_requests(fake_openai)) == 1

    clock.now += timedelta(minutes=4)
    deadline = time.monotonic() + HANG_GUARD
    while len(_invoice_requests(fake_openai)) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.02)
