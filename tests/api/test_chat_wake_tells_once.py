"""A card's outcome wakes its chat once: a second wake for an outcome Atlas already heard starts
no turn (formal/chat_cards, ToldOnce). Two looks for one send can both end in a wake after a
restart: the start-up look's and `_execute`'s after a Try again."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.api import chat_wakes
from atlas.config import Efforts, LanguageModelConfig
from atlas.harness.agent import Agent
from atlas.store import approvals, sessions
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI

NOW = 1791558000.0
TO_PRIYA = {
    "to": ["priya@northwind.io"],
    "cc": [],
    "bcc": [],
    "attachments": [],
    "subject": "Q1 pricing",
    "body": "Hi Priya,\n\nThursday?",
}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


@pytest.fixture
def agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    return Agent(
        database,
        fake_openai.client(),
        language_model=LanguageModelConfig(
            model="gpt-6-luna",
            effort=Efforts(
                run="high",
                compression_summary="high",
                memory_upkeep="high",
                title="none",
                rolodex="low",
                vision="medium",
            ),
            compress_at_tokens=250_000,
        ),
        profile="dana",
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


def _sent_in_a_chat(database: sqlite3.Connection) -> approvals.Card:
    sessions.create_session(database, "chat-1", source="chat", model="m", now=NOW)
    card = approvals.create_card(
        database,
        session_id="chat-1",
        tool_call_id="call-1",
        connection_id=None,
        account="sam@acmecloud.com",
        kind="email.send",
        payload=TO_PRIYA,
        summary="Email to priya@northwind.io: Q1 pricing",
        now=NOW,
    )
    assert approvals.start_sending(database, card.id, TO_PRIYA, now=NOW, by="pressed")
    sent = approvals.finish(database, card.id, "sent")
    assert sent is not None
    return sent


def _turns(database: sqlite3.Connection) -> list[str]:
    return [
        row[0]
        for row in database.execute("SELECT id FROM tasks WHERE session_id='chat-1' ORDER BY rowid")
    ]


def test_a_second_wake_for_an_outcome_atlas_heard_starts_no_turn(
    database: sqlite3.Connection, agent: Agent
) -> None:
    card = _sent_in_a_chat(database)
    chat_wakes.wake(agent, database, [card], now=NOW)
    [woken] = _turns(database)
    # The woken turn ran and ended, having heard the send.
    database.execute("UPDATE tasks SET status='completed' WHERE id=?", (woken,))
    database.commit()

    chat_wakes.wake(agent, database, [card], now=NOW + 1)

    assert _turns(database) == [woken]
