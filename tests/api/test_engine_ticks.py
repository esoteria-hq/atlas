"""The engine's own ticks, called directly with a moment as each pass of the pass loop calls them
(`api.own_work`), with no engine started: the hourly tidy-up admits its one run while a card on an
Open item is on Home, and none again within the hour, a restarted engine's tick included. The
memory upkeep and the skill review are
jobs, tested on a clock in `test_upkeep_jobs.py`."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.api.tidy_up import TidyUp
from atlas.config import language_model
from atlas.harness.agent import Agent
from atlas.harness.openai_transport import OpenAITransport
from atlas.store.db import connect
from tests.api.tidy_ups import a_card_on_its_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI

HOUR = 3600.0


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


@pytest.fixture
def transport(fake_openai: FakeOpenAI, database: sqlite3.Connection) -> OpenAITransport:
    return OpenAITransport(
        fake_openai.client(), model=language_model().model, profile="dana", database=database
    )


def _tidy_ups(database: sqlite3.Connection) -> list[str]:
    """The status of each hourly tidy-up run admitted, oldest first (not the one-time look over
    the Open items carried in, which runs on the same toolset)."""
    rows = database.execute(
        "SELECT t.status FROM tasks t JOIN sessions s ON s.id = t.session_id"
        " WHERE s.surface = 'tidy_up' ORDER BY t.created_at"
    )
    return [row[0] for row in rows]


def test_the_tidy_up_admits_one_run_for_a_card_on_its_item_and_waits_out_the_hour(
    fake_openai: FakeOpenAI, clock: MovableClock, database: sqlite3.Connection
) -> None:
    agent = Agent(
        database, fake_openai.client(), language_model=language_model(), profile="dana", clock=clock
    )
    tidy = TidyUp(agent, database)
    a_card_on_its_item(clock)
    now = clock().timestamp()

    tidy.tick(now)
    assert _tidy_ups(database) == ["ready"]
    database.execute("UPDATE tasks SET status='completed' WHERE status='ready'")
    tidy.tick(now + HOUR - 1)
    assert _tidy_ups(database) == ["completed"]
    tidy.tick(now + HOUR)

    assert _tidy_ups(database) == ["completed", "ready"]
    assert fake_openai.requests == []


def test_a_restarted_engine_reads_the_last_tidy_up_from_its_task_and_waits_out_its_hour(
    fake_openai: FakeOpenAI, clock: MovableClock, database: sqlite3.Connection
) -> None:
    agent = Agent(
        database, fake_openai.client(), language_model=language_model(), profile="dana", clock=clock
    )
    a_card_on_its_item(clock)
    now = clock().timestamp()
    TidyUp(agent, database).tick(now)
    database.execute("UPDATE tasks SET status='completed' WHERE status='ready'")

    restarted = TidyUp(agent, database)
    restarted.tick(now + HOUR - 1)
    assert _tidy_ups(database) == ["completed"]
    restarted.tick(now + HOUR)

    assert _tidy_ups(database) == ["completed", "ready"]
