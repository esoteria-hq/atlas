"""A routine's run that can't go on until the user reconnects an account waits for it with no card
of its own: the connection's own stuck card tells the user once, a later run of the routine joins
the wait quietly, and the run carries on by itself once the account is connected again, or stops
once it is removed (.scratch/routines-rework/issues/08-failing-routines-fix-themselves.md)."""

from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import db
from atlas.store.connections import (
    Connection,
    delete_connection,
    find_connection,
    mark_needs_reconnect,
)
from atlas.store.connections import save_connection as connect
from tests.api.event_routine_cases import event_routine, warm
from tests.api.loop_passes import notifications_of
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note
from tests.fakes.fake_slack import FakeSlack
from tests.waits import until

PIPELINE = {
    "name": "Pipeline read",
    "instruction": "Read my HubSpot pipeline and tell me which deals went quiet this week.",
    "trigger": {"kind": "schedule", "cron": "0 9 * * *"},
}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def hubspot(clock: MovableClock) -> Connection:
    """The user's HubSpot, connected and then refusing Atlas's sign-in."""
    with closing(db.connect()) as database:
        account = connect(
            database,
            provider="hubspot",
            address="rep@acme.com",
            name="Acme",
            scopes=(),
            now=clock().timestamp(),
        )
        mark_needs_reconnect(database, account, "HubSpot refused the sign-in.")
    return account


def blocked_on_hubspot() -> ToolCall:
    words = "HubSpot needs reconnecting before Atlas can read the pipeline."
    return ToolCall(
        "PublishResultCard",
        {
            "title": "Pipeline read waits on HubSpot",
            "text": words,
            "category": "grow",
            "reason": "The pipeline read finds deals going quiet.",
            "stuck_reason": words,
            "stuck_fix": "connect",
            "connector": "hubspot",
        },
    )


def task(rpc: Rpc, task_id: str) -> Json:
    return next(
        t for t in rpc.call("task.list", {"task_id": task_id})["tasks"] if t["id"] == task_id
    )


def held(rpc: Rpc, task_id: str) -> Json:
    return until(lambda: (found := task(rpc, task_id))["wait_reason"] == "lost-access" and found)


def connection_cards(rpc: Rpc) -> list[Json]:
    return [c for c in rpc.call("execution.list")["cards"] if c["origin"]["kind"] == "connection"]


def test_a_timed_run_waits_for_a_reconnect_told_once_and_carries_on_by_itself(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    account = hubspot(clock)
    routine = rpc.call("routine.save", PIPELINE)["routine"]
    fake_openai.reply(blocked_on_hubspot())

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]

    assert held(rpc, task_id)["status"] == "waiting"
    card = rpc.call("execution.get", {"task_id": task_id})["card"]
    assert (card["stuck_reason"], card["needs_you"]) == (None, False)
    assert notifications_of(task_id) == 0
    later = rpc.call("routine.run", {"routine_id": routine["id"]})
    assert (later["status"], later["task_id"]) == ("running", task_id)
    [told] = until(lambda: connection_cards(rpc))
    assert (told["stuck_fix"], told["stuck_connector"]) == ("connect", "hubspot")
    assert notifications_of(told["id"]) == 1

    fake_openai.reply("Two deals went quiet this week: Acme pilot and Globex renewal.")
    with closing(db.connect()) as database:
        connect(
            database,
            provider="hubspot",
            address=account.address,
            name="Acme",
            scopes=(),
            now=clock().timestamp(),
        )

    until(lambda: task(rpc, task_id)["status"] == "completed")
    # The run's own calls: reconnecting HubSpot also starts the account's first review, a Wake-up
    # of its own that may call the model before or after this run's last call.
    calls = [request for request in fake_openai.requests if task_id in task_note(request)]
    assert "I connected HubSpot: carry on." in str(calls[-1]["input"])
    assert len(calls) == 2


def test_a_run_waiting_for_a_reconnect_stops_once_the_account_is_removed(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    account = hubspot(clock)
    routine = rpc.call("routine.save", PIPELINE)["routine"]
    fake_openai.reply(blocked_on_hubspot())
    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]
    held(rpc, task_id)

    with closing(db.connect()) as database:
        delete_connection(database, account.id)

    until(lambda: task(rpc, task_id)["status"] == "stopped")
    assert len(fake_openai.requests) == 1
    assert notifications_of(task_id) == 0


def test_a_run_of_an_event_routine_whose_account_needs_reconnecting_waits_before_it_starts(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    clock: MovableClock,
) -> None:
    account = warm(rpc, browser, fake_slack, fake_openai, clock)
    routine = event_routine(rpc, account, "Invoice")
    with closing(db.connect()) as database:
        mark_needs_reconnect(
            database, find_connection(database, account), "Slack revoked Atlas's token."
        )
    asked = len(fake_openai.requests)

    task_id = rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"]

    assert held(rpc, task_id)["status"] == "waiting"
    assert notifications_of(task_id) == 0
    assert len(fake_openai.requests) == asked
