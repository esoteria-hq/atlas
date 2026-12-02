"""Unasked notifications wait for a bounded comparison of simultaneous cards before ringing."""

import json
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas.store import execution_attention, notifications, open_items
from atlas.store.db import connect
from tests.api.document_records import work
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def real_settle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notifications, "SETTLE", 120.0)


def pending_question(clock: MovableClock, heading: str) -> tuple[str, str]:
    """A shown question on a distinct Open item, with its ordinary unasked notice."""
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


def test_simultaneous_duplicate_cards_merge_before_either_notice_can_ring(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    kept, item = pending_question(clock, "Fix desktop CI?")
    clock.now += timedelta(seconds=60)
    duplicate, other = pending_question(clock, "Fix the renderer typecheck?")
    hold = Hold()
    fake_openai.reply(
        hold,
        ToolCall(
            "UpdateOpenItems",
            {
                "action": "withdraw_card",
                "id": other,
                "card": duplicate,
                "reason": "The desktop CI card already covers this failure.",
            },
        ),
        when=settling,
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            {
                "action": "close",
                "id": other,
                "why": f"merged into {item}",
                "evidence": "Both checks report the same renderer failure.",
            },
        ),
        when=settling,
    )
    fake_openai.reply(
        "The duplicate is merged; the remaining decision still needs the user.", when=settling
    )

    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    clock.now += timedelta(seconds=61)
    hold.wait_reached()
    assert rpc.call("notification.claim", {"device_id": "mac"})["notifications"] == []
    hold.release()

    deadline = time.monotonic() + HANG_GUARD
    while not (notices := rpc.call("notification.claim", {"device_id": "mac"})["notifications"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert [notice["task_id"] for notice in notices] == [kept]
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
    with closing(connect()) as database:
        assert execution_attention.find(database, duplicate).dismissed
        closed = open_items.get(database, other)
        assert closed is not None and closed.status == "dropped"


def test_one_pending_card_rings_without_a_comparison_call(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    card, _ = pending_question(clock, "Fix desktop CI?")
    clock.now += timedelta(seconds=121)
    deadline = time.monotonic() + HANG_GUARD
    while not (notices := rpc.call("notification.claim", {"device_id": "mac"})["notifications"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert [notice["task_id"] for notice in notices] == [card]
    assert not [request for request in fake_openai.requests if settling(request)]


def test_distinct_cards_keep_both_notifications_and_the_comparison_reads_closed_items(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    first, _ = pending_question(clock, "Fix desktop CI?")
    clock.now += timedelta(seconds=60)
    second, _ = pending_question(clock, "Confirm the Acme renewal?")
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "past-work",
                "text": "Last week's Windows failure is fixed",
                "done_when": "Windows is green",
                "waiting_on": "them",
            },
            evidence="Windows passed.",
            task_id="",
            now=clock().timestamp(),
        )
        open_items.change(
            database,
            item.id,
            item.revision,
            {},
            resolution="fulfilled",
            evidence="Windows passed.",
            task_id="",
            now=clock().timestamp(),
        )
    fake_openai.reply("These are separate decisions; keep both.", when=settling)
    clock.now += timedelta(seconds=61)
    deadline = time.monotonic() + HANG_GUARD
    while not (notices := rpc.call("notification.claim", {"device_id": "mac"})["notifications"]):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert [notice["task_id"] for notice in notices] == [first]
    rpc.call("notification.ack", {"device_id": "mac", "ids": [notices[0]["id"]]})
    assert rpc.call("notification.claim", {"device_id": "windows"})["notifications"] == []
    clock.now += timedelta(seconds=60)
    assert [
        notice["task_id"]
        for notice in rpc.call(
            "notification.claim",
            {"device_id": "windows"},
        )["notifications"]
    ] == [second]
    [request] = [request for request in fake_openai.requests if settling(request)]
    # One line per closed item, never blocks cut at a character count.
    assert f"- {item.id}: Last week's Windows failure is fixed · closed " in str(request["input"])
    assert "- Done when: Windows is green" not in str(request["input"])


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
