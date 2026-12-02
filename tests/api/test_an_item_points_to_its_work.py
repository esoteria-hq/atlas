"""An Open item points to the runs that worked on it
(.scratch/acts-ahead/issues/03-an-item-points-to-the-work-done-on-it.md): a later Wake-up's read
of the item names the earlier one on Work so far, a quiet one too, by the session ReadTranscript
opens, and not itself; once both ended the block lists them with how each ended; and a run whose
session expired is no longer listed."""

import sqlite3
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import closing
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api import finished_work_expiry
from atlas.api.live_sessions import LiveSessions
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations.providers import Providers
from atlas.store import open_items, open_items_file, tasks
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers
from atlas.store.sessions import Message, add_message, create_session
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_an_item_owns_its_works_card import output_of, quiet_wake_up, written
from tests.api.test_cards_belong_to_open_items import wake_up
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until

DAY = 86400.0
NOW = 1_800_000_000.0


def work_so_far(block: str) -> str:
    [line] = [line for line in block.splitlines() if line.startswith("- Work so far:")]
    return line


def block(item: str) -> str:
    with closing(connect()) as database:
        found = open_items_file.block_of(database, item, now=time.time())
    assert found is not None
    return found


def session_of(task_id: str) -> str:
    with closing(connect()) as database:
        found = tasks.find(database, task_id)
    assert found is not None
    return found.session_id


def test_a_later_wake_up_reads_the_quiet_one_before_it_on_work_so_far(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply("Dana's handoff is tracked; nothing for the user yet.")
    assert post(browser, body(when=time.time())).status_code == 200
    quiet = session_of(until(quiet_wake_up))
    [item] = written(fake_openai)
    reading = {"action": "read", "id": item}
    fake_openai.reply(ToolCall("UpdateOpenItems", reading, call_id="read"))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "open_item": item}))

    card = wake_up(rpc, browser, "two", time.time() + 60)

    later = card["task"]["session_id"]
    read = work_so_far(str(output_of(fake_openai, "read")["block"]))
    assert f"finished quietly (session {quiet})" in read and later not in read
    listed = work_so_far(block(item)).removeprefix("- Work so far: ").split("; ")
    assert [entry.split(" ")[0] for entry in listed] == ["Wake-up", "Wake-up"]
    assert listed[0].endswith(f", card shown (session {later})")
    assert listed[1].endswith(f", finished quietly (session {quiet})")


@pytest.fixture
async def engine() -> AsyncIterator[tuple[sqlite3.Connection, Agent, LiveSessions]]:
    database = connect()
    agent = Agent(database, None, language_model=config.language_model(), profile="dana")
    try:
        yield database, agent, LiveSessions(numbers=StoredEventNumbers(database))
    finally:
        await agent.aclose()
        database.close()


@pytest.mark.anyio
async def test_a_run_whose_session_expired_is_no_longer_listed(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    database, agent, sessions = engine
    at = NOW - 45 * DAY
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source="event", model="gpt-6-luna", now=at)
    message = add_message(database, session_id, Message("user", "Dana wrote"), now=at)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction="Dana wrote",
        trigger="event",
        toolset="wake_up",
        owner="test",
        now=at,
    )
    values = {
        **{name: value for name, value in TRACKED.items() if name not in ("action", "evidence")},
        "check_at": NOW + DAY,
    }
    item = open_items.add(database, values, evidence="Dana's email.", task_id="", now=at)
    open_items.change(
        database,
        item.id,
        1,
        {"notes": "Dana wants Friday."},
        evidence="Her email.",
        task_id=task.id,
        now=at,
    )
    database.execute("UPDATE tasks SET status='completed', updated_at=? WHERE id=?", (at, task.id))
    database.commit()
    assert session_id in work_so_far(block(item.id))

    using = Using(database, Providers(), lambda: datetime.fromtimestamp(NOW, UTC))
    gone = await finished_work_expiry.expire(database, agent, sessions, None, using=using, now=NOW)

    assert gone == 1
    assert work_so_far(block(item.id)) == "- Work so far: none"
