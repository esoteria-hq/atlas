"""When Atlas makes a guest's ask: once per ask, with the week's real day in its note, never a
day 2 ask in the day before day 6's, and in a chat whose name "Your free week" the titler keeps."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any, cast

import pytest

from atlas.harness.agent import Agent
from atlas.proactive import guest_asks
from atlas.store import guest_feedback, model_keys, session_titles, sessions, tasks
from atlas.store.db import connect
from atlas.store.guest_feedback import DAY

START = 1_800_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        guest_feedback.set_week(database, started_at=START, paid_at=None)
        yield database


class Turns:
    def __init__(self) -> None:
        self.told: list[tuple[str, str]] = []

    def __call__(
        self, agent: Agent, database: sqlite3.Connection, session_id: str, told: str, *, now: float
    ) -> tasks.Task:
        self.told.append((session_id, told))
        return cast(Any, None)


def _due(database: sqlite3.Connection, turns: Turns, at: float) -> None:
    guest_asks.ask_due(cast(Agent, None), database, at, own_turn=turns)


def test_each_ask_starts_one_turn_and_its_note_says_the_real_day(
    database: sqlite3.Connection,
) -> None:
    turns = Turns()

    _due(database, turns, START + 2 * DAY + 3600)
    _due(database, turns, START + 2 * DAY + 7200)

    [(_, told)] = turns.told
    assert "It is day 3 of the user's free week" in told
    assert set(guest_feedback.asks(database)) == {2}


def test_a_day_2_ask_isnt_made_in_the_day_before_day_6s(database: sqlite3.Connection) -> None:
    turns = Turns()

    _due(database, turns, START + 4 * DAY + 3600)
    _due(database, turns, START + 5 * DAY + 3600)

    [(_, told)] = turns.told
    assert "It is day 6 of the user's free week" in told
    assert set(guest_feedback.asks(database)) == {6}


def test_a_guest_on_their_own_key_who_hasnt_paid_is_still_asked_on_day_2_and_day_6(
    database: sqlite3.Connection,
) -> None:
    # The Plan the gateway names says whose model key Atlas uses, not whether the guest paid:
    # only the builder's paid mark ends the asks.
    model_keys.remember_plan(database, "own-key")
    turns = Turns()

    _due(database, turns, START + DAY + 60)
    _due(database, turns, START + 5 * DAY + 60)

    [(_, day_2), (_, day_6)] = turns.told
    assert "It is day 2 of the user's free week" in day_2
    assert "It is day 6 of the user's free week" in day_6
    assert set(guest_feedback.asks(database)) == {2, 6}


def test_the_titler_keeps_the_free_weeks_name(database: sqlite3.Connection) -> None:
    turns = Turns()
    _due(database, turns, START + DAY + 60)
    [(session_id, _)] = turns.told

    renamed = sessions.set_title(database, session_id, "Feedback on Atlas", source="llm")

    assert not renamed
    found = sessions.find_session(database, session_id)
    assert found is not None and found.title == guest_asks.CHAT_TITLE
    assert session_id not in session_titles.unnamed_chats(database, fewer_tries_than=99)


def test_an_ask_is_recorded_once(database: sqlite3.Connection) -> None:
    first = guest_feedback.asked(database, 2, None, now=START + DAY)
    again = guest_feedback.asked(database, 2, None, now=START + DAY + 60)

    assert (first, again) == (True, False)


def test_the_titler_reads_the_users_words_and_never_atlas_s_hidden_note(
    database: sqlite3.Connection,
) -> None:
    sessions.create_session(database, "chat", source="chat", model="m", now=START)
    hidden = sessions.DisplayMetadata(from_atlas=True, hidden=True)
    note = sessions.Message("user", "[Atlas note, not from the user] Ask", display_metadata=hidden)
    sessions.add_message(database, "chat", note, now=START)
    sessions.add_message(database, "chat", sessions.Message("user", "Rules confused me"), now=START)

    assert session_titles.users_words(database, "chat", chars=1_000) == "Rules confused me"
