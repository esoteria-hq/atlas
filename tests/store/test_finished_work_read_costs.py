"""What the engine reads after every saved change costs the same however much finished work the
user has: each read starts from what may be waiting, never from every finished task."""

import sqlite3
from collections.abc import Callable
from contextlib import closing

import pytest

from atlas.store import (
    briefs,
    coding_jobs,
    execution_cards,
    github_events,
    login_cards,
    rounds,
    sessions,
)
from atlas.store.db import connect, transaction

NOW = 1_800_000_000.0
READS: dict[str, Callable[[sqlite3.Connection], object]] = {
    "briefs.publish": briefs.publish,
    "coding_jobs.ends_unheard": coding_jobs.ends_unheard,
    "execution_cards.deliver_due": lambda database: execution_cards.deliver_due(database, NOW),
    "github_events.ended_by": github_events.ended_by,
    "login_cards.signed_in": login_cards.signed_in,
    "rounds.last_ended": rounds.last_ended,
}


def _finished_chat_turns(database: sqlite3.Connection, count: int) -> None:
    sessions.create_session(database, "chat", source="chat", model="gpt", now=NOW)
    with transaction(database):
        database.executemany(
            "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,result,"
            "created_at,updated_at) VALUES(?,'chat',1,'Ask','chat','chat','completed','Done',?,?)",
            [(f"turn-{number}", NOW, NOW) for number in range(count)],
        )


def _sqlite_steps(
    database: sqlite3.Connection, read: Callable[[sqlite3.Connection], object]
) -> int:
    steps = 0

    def counted() -> int:
        nonlocal steps
        steps += 1
        return 0

    read(database)
    database.set_progress_handler(counted, 1)
    try:
        read(database)
    finally:
        database.set_progress_handler(None, 0)
    return steps


@pytest.mark.parametrize("name", READS)
def test_finished_work_adds_nothing_to_what_a_saved_change_reads(name: str) -> None:
    with closing(connect()) as database:
        before = _sqlite_steps(database, READS[name])
        _finished_chat_turns(database, 1_000)

        assert _sqlite_steps(database, READS[name]) <= before + 50
