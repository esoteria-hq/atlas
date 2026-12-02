"""The Round's work stays the Round's after the Round's own session is gone: a Round forty days
ago, whose session and Wake-up `finished_work_expiry` takes after thirty, still leaves its item's
Next checks refused the user's money apps, the one running and the next one admitted alike
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

import sqlite3
from collections.abc import AsyncIterator

import pytest

from atlas import config
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent
from atlas.store import (
    next_check_authority,
    next_checks,
    observations,
    open_items,
    round_started,
    round_wake_ups,
    tasks,
)
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers
from tests.api.test_finished_work_expiry import (
    DAY,
    NOW,
    _expire,  # pyright: ignore[reportPrivateUsage] - the expiry those tests run
    _work,  # pyright: ignore[reportPrivateUsage] - work ended as those tests end it
)

pytestmark = pytest.mark.anyio
GOAL = {
    "goal_key": "acme-renewal",
    "text": "Acme's renewal invoice is due.",
    "done_when": "Acme paid.",
    "next": "Look for the payment.",
    "waiting_on": "them",
    "check_at": NOW - DAY,
}


@pytest.fixture
async def engine() -> AsyncIterator[tuple[sqlite3.Connection, Agent, LiveSessions]]:
    database = connect()
    agent = Agent(database, None, language_model=config.language_model(), profile="dana")
    try:
        yield database, agent, LiveSessions(numbers=StoredEventNumbers(database))
    finally:
        await agent.aclose()
        database.close()


def _admitted(
    database: sqlite3.Connection, task_id: str, found: observations.Observation, kind: str
) -> None:
    """`task_id` admitted for `found` with its card, as `events.enqueue` admits a Wake-up."""
    receipt = observations.receive(database, found, found.occurred_at)
    observations.admit(database, receipt.id, task_id)
    database.execute(
        "INSERT INTO execution_cards(task_id,title,scheduled_at,origin_kind,origin_id,open_item_id)"
        " VALUES(?,'Acme',?,?,?,?)",
        (task_id, found.occurred_at, kind, receipt.id, found.context["item"]),
    )
    round_started.admitted(database, task_id)


def _check(database: sqlite3.Connection, item_id: str) -> tasks.Task:
    """A Next check of the item firing now, its Wake-up admitted and running."""
    _, check_id, _ = _work(database, ended_days_ago=0, words="The check.")
    database.execute("UPDATE tasks SET status='running' WHERE id=?", (check_id,))
    item = open_items.get(database, item_id)
    assert item is not None
    _admitted(database, check_id, next_checks.observation(item, NOW), "check")
    check = tasks.find(database, check_id)
    assert check is not None
    return check


async def test_a_round_items_checks_stay_refused_after_the_rounds_work_expires(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    database = engine[0]
    # The Round, 40 days ago, and the Wake-up it started, which opened an item.
    _, round_id, _ = _work(database, ended_days_ago=40, source="round", toolset="round")
    _, wake_up_id, _ = _work(database, ended_days_ago=40, words="Acme's renewal is due.")
    starter = round_wake_ups.Starter(round_id, "round")
    then = NOW - 40 * DAY
    item = open_items.add(database, dict(GOAL), evidence="Seen.", task_id=wake_up_id, now=then)
    _admitted(
        database, wake_up_id, round_wake_ups.observation(item, "Due.", [], starter, then), "event"
    )
    wake_up = tasks.find(database, wake_up_id)
    assert wake_up is not None
    next_check_authority.keep(database, item.id, wake_up, limits=[], ends_at=None)
    running = _check(database, item.id)
    database.commit()

    assert await _expire(engine) >= 1
    assert tasks.find(database, round_id) is None

    assert round_started.by_the_round(database, running)
    assert round_started.by_the_round(database, _check(database, item.id))
