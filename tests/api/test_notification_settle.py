"""Unasked notifications wait for a bounded comparison of simultaneous cards before ringing."""

import json
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas.store import notifications, open_items
from atlas.store.db import connect
from tests.api.document_records import work
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def real_settle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notifications, "SETTLE", 120.0)


def pending_question(clock: MovableClock, heading: str) -> tuple[str, str]:
    task = work("event", heading, clock.now)
    now = clock().timestamp()
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": heading,
                "text": heading,
                "done_when": "CI is green",
                "waiting_on": "user",
            },
            evidence="The CI check is red.",
            task_id="",
            now=now,
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id,visible,shown_at,open_item_id) VALUES(?,NULL,?,?,'event','o',1,?,?)",
            (task.id, heading, now, now, item.id),
        )
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='answer' WHERE id=?", (task.id,)
        )
        database.execute(
            "INSERT INTO task_steps(task_id,call_id,name,arguments,status,output) "
            "VALUES(?,'ask','AskUserQuestion',?,'completed','{}')",
            (task.id, json.dumps({"questions": [{"question": heading, "options": ["Yes", "No"]}]})),
        )
        notifications.tell(database, task.id, "question", now)
    return task.id, item.id


def settling(request: dict[str, Any]) -> bool:
    return "notification settle" in str(request.get("input"))


def test_a_failed_comparison_retries_once_then_releases_distinct_cards(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("atlas.api.notification_settle._RETRY_AFTER", 0.0)
    first, _ = pending_question(clock, "Fix desktop CI?")
    second, _ = pending_question(clock, "Confirm the Acme renewal?")
    fake_openai.fail(400, "invalid_request_error", when=settling)
    fake_openai.fail(400, "invalid_request_error", when=settling)
    clock.now += timedelta(seconds=121)
    deadline = time.monotonic() + HANG_GUARD
    while len(notices := rpc.call("notification.claim", {"device_id": "mac"})["notifications"]) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert {notice["task_id"] for notice in notices} == {first, second}
    assert len([request for request in fake_openai.requests if settling(request)]) == 2


def test_comparisons_that_never_finish_cannot_hold_notifications_forever(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("atlas.api.notification_settle._RETRY_AFTER", 0.0)
    first, _ = pending_question(clock, "Fix desktop CI?")
    second, _ = pending_question(clock, "Confirm the Acme renewal?")
    first_wait, second_wait = Hold(), Hold()
    fake_openai.reply(first_wait, "These decisions are distinct.", when=settling)
    fake_openai.reply(second_wait, "These decisions are distinct.", when=settling)
    clock.now += timedelta(seconds=121)
    try:
        first_wait.wait_reached()
        clock.now += timedelta(minutes=6)
        second_wait.wait_reached()
        assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
        clock.now += timedelta(minutes=6)
        deadline = time.monotonic() + HANG_GUARD
        while (
            len(notices := rpc.call("notification.claim", {"device_id": "mac"})["notifications"])
            < 2
        ):
            assert time.monotonic() < deadline
            time.sleep(0.05)
        assert {notice["task_id"] for notice in notices} == {first, second}
        assert len([request for request in fake_openai.requests if settling(request)]) == 2
    finally:
        first_wait.release()
        second_wait.release()
