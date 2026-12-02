"""Work waiting on the user's card keeps waiting on it when the cloud computer runs out of time,
so the user's decision carries it on (live 2026-11-10: four email cards' work was relabelled out
of cloud computer time twenty minutes after each card, and Send woke nothing). Work the decision
carried on that uses the computer finishes its turn, then pauses for it as any work does; work
that answered in that turn is done."""

import time
import uuid
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.machine_broker import ComputerUsage
from atlas.store import allowances, computer_costs, sessions, stuck_cards, tasks, waits
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_decided_cards_reach_atlas import MAILBOX, prepared
from tests.api.test_routine_cards import wait_for_card
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, task_note
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD, until

_METER = ComputerUsage("local-test-computer", 0, 0, True)
_HOURS_USED = ComputerUsage("local-test-computer", 720_000, 0.1, True, out_of_hours=True)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _holds_computer_time(task_id: str) -> None:
    with closing(connect()) as database:
        token = allowances.execution_allowance.set(allowances.ExecutionAllowance(database, task_id))
        try:
            computer_costs.admit(database, _METER)
        finally:
            allowances.execution_allowance.reset(token)


def _upkeep_took_back_its_time(task_id: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while True:
        with closing(connect()) as database:
            left = database.execute(
                "SELECT 1 FROM computer_admissions WHERE task_id=?", (task_id,)
            ).fetchone()
        if left is None:
            return
        assert time.monotonic() < deadline, "no upkeep pass met the spent computer time"
        time.sleep(0.05)


def test_sending_a_card_carries_its_work_on_after_its_computer_time_ran_out(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    work, email, _ = prepared(rpc, browser, fake_openai, fake_google)
    _holds_computer_time(work["id"])
    fake_cloud_computer.broker.meter = _HOURS_USED
    _upkeep_took_back_its_time(work["id"])

    waiting = rpc.call("execution.get", {"task_id": work["id"]})["card"]["task"]
    assert (waiting["status"], waiting["wait_reason"]) == ("waiting", "approval")
    with closing(connect()) as database:
        assert stuck_cards.find(database, work["id"]) is None

    fake_openai.reply("Priya has the pricing.")
    rpc.call("approval.decide", {"approval_id": email["id"], "decision": "approve"})
    wait_for_card(rpc, work["id"], "completed")
    assert len(fake_google.sent(MAILBOX)) == 1


def _task(task_id: str) -> tasks.Task:
    with closing(connect()) as database:
        found = tasks.find(database, task_id)
    assert found is not None
    return found


def test_a_helper_paused_with_its_cards_work_carries_on_when_the_card_is_sent(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    work, email, _ = prepared(rpc, browser, fake_openai, fake_google)
    with closing(connect()) as database:
        # A helper works in a session of its own, as Atlas starts every Subagent: one session
        # runs one run at a time, and the user's Send wakes the helper and its card's work at once.
        own_session, asked = uuid.uuid4().hex, "Find the pricing sheet"
        sessions.create_session(database, own_session, source="job", model="", now=time.time())
        helper = tasks.begin(
            database,
            session_id=own_session,
            message_id=sessions.add_message(
                database, own_session, sessions.Message("user", asked), now=time.time()
            ),
            instruction=asked,
            trigger="event",
            toolset="proactive",
            owner="helper",
            now=time.time(),
            parent_id=work["id"],
        )
        # Between its turns: it lost its place, which Atlas picks up again after a minute.
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='checkpoint',owner=NULL,lease_until=0 "
            "WHERE id=?",
            (helper.id,),
        )
    _holds_computer_time(work["id"])
    fake_cloud_computer.broker.meter = _HOURS_USED
    _upkeep_took_back_its_time(work["id"])
    paused = _task(helper.id)
    assert (paused.status, paused.wait_reason) == ("waiting", "budget")

    fake_openai.fallback_reply(
        "Found the pricing sheet.",
        when=lambda body: f'"task_id": "{helper.id}"' in task_note(body),
    )
    fake_openai.fallback_reply(
        "Priya has the pricing.",
        when=lambda body: f'"task_id": "{work["id"]}"' in task_note(body),
    )
    rpc.call("approval.decide", {"approval_id": email["id"], "decision": "approve"})

    carried = until(lambda: (found := _task(helper.id)).status == "completed" and found)
    assert carried.wait_reason is None
    wait_for_card(rpc, work["id"], "completed")


def _run_calls(fake_openai: FakeOpenAI) -> int:
    return len([body for body in fake_openai.requests if not is_side_call(body)])


def _carried_on_as_the_hours_run_out(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
    reply: ToolCall | str,
) -> tuple[str, int]:
    """Send on the card's email carries its work on, and the month's hours run out while the
    run's model call is out: the work's id, and the run's model calls made by its answer."""
    work, email, _ = prepared(rpc, browser, fake_openai, fake_google)
    fake_cloud_computer.broker.meter = _HOURS_USED
    _holds_computer_time(work["id"])
    _upkeep_took_back_its_time(work["id"])
    held = Hold()
    fake_openai.reply(held, reply)
    fake_openai.fallback_reply(
        "Priya has the pricing.", when=lambda body: f'"task_id": "{work["id"]}"' in task_note(body)
    )
    rpc.call("approval.decide", {"approval_id": email["id"], "decision": "approve"})
    held.wait_reached()
    try:
        _holds_computer_time(work["id"])
        _upkeep_took_back_its_time(work["id"])
        mid_turn = _task(work["id"]).status
        with closing(connect()) as database:
            stuck_mid_turn = stuck_cards.find(database, work["id"])
        asked = _run_calls(fake_openai)
    finally:
        held.release()
    assert (mid_turn, stuck_mid_turn) == ("running", None)
    return work["id"], asked


def test_work_that_answers_in_the_turn_the_hours_run_out_ends_done_not_paused(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    work, _ = _carried_on_as_the_hours_run_out(
        rpc, browser, fake_openai, fake_google, fake_cloud_computer, "Priya has the pricing."
    )
    ended = until(lambda: (found := _task(work)).status not in {"running", "ready"} and found)
    with closing(connect()) as database:
        stuck = stuck_cards.find(database, work)
    assert (ended.status, ended.wait_reason, stuck) == ("completed", None, None)
    assert len(fake_google.sent(MAILBOX)) == 1


def test_work_with_a_next_step_finishes_its_turn_then_pauses_for_spent_hours_and_says_so(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    work, asked = _carried_on_as_the_hours_run_out(
        rpc,
        browser,
        fake_openai,
        fake_google,
        fake_cloud_computer,
        ToolCall("TodoWrite", {"todos": [{"content": "Tell Priya", "status": "pending"}]}),
    )
    paused = until(lambda: (found := _task(work)).status == "waiting" and found)
    with closing(connect()) as database:
        stuck = stuck_cards.find(database, work)
        told = database.execute(
            "SELECT kind FROM task_notifications WHERE task_id=?", (work,)
        ).fetchall()
    assert paused.wait_reason == "budget"
    assert stuck is not None and stuck.reason == waits.PAUSED_ON_THE_REP["budget"]
    assert ("stuck",) in told
    assert _run_calls(fake_openai) == asked, "a model call went after the hours ran out"
    assert len(fake_google.sent(MAILBOX)) == 1
