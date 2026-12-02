"""A Comeback that spoke raises one notification that opens its chat, as Atlas writing first: it
waits for the user's hours and counts against the day's number; a silent one raises none; a
question it asks notifies as that card does, also only in the user's hours
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import json
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime, time

from atlas import config
from atlas.config_proactivity import Hours, WritingFirst
from atlas.store import notifications, sessions, tasks
from atlas.store.db import connect
from tests.store.comeback_turns import came_back, chats_item
from tests.store.work_origins import asked

DAY = datetime(2026, 11, 9, tzinfo=UTC)
WORDS = "The Harbour dropped to €180 a night. Want me to book it?"


def at(hour: int, minute: int = 0) -> float:
    return DAY.replace(hour=hour, minute=minute).timestamp()


def from_nine() -> None:
    config.save_rep_timezone("UTC")
    config.save_writing_first(WritingFirst(hours=Hours(start=time(9), end=time(20))))


def _sends(database: sqlite3.Connection, turn: tasks.Task, words: str, now: float) -> None:
    """The turn's SendToUser that worked, stored as its run stores it."""
    call = sessions.ToolCall("call-" + turn.id, "SendToUser", json.dumps({"content": words}))
    sessions.add_message(
        database,
        turn.session_id,
        sessions.Message("assistant", "", tool_calls=(call,)),
        now=now,
        task_id=turn.id,
    )
    sessions.add_message(
        database,
        turn.session_id,
        sessions.Message(
            "tool", json.dumps({"sent": True}), tool_call_id=call.call_id, tool_name="SendToUser"
        ),
        now=now,
        task_id=turn.id,
    )


def _comeback(now: float, words: str | None) -> tuple[str, str]:
    """A Comeback at `now` that ended having said `words`, or nothing; its chat and its task."""
    with closing(connect()) as database:
        chat, item = chats_item(database, uuid.uuid4().hex)
        turn = came_back(database, chat, item.id, now)
        if words is not None:
            _sends(database, turn, words, now)
        assert tasks.finish(database, turn, "completed", now=now)
        database.commit()
        return chat.session_id, turn.id


def _claimed(now: float, viewing: str | None = None) -> list[dict[str, object]]:
    """The notices the Mac claims at `now` and shows, each acknowledged as it does."""
    with closing(connect()) as database:
        claimed = notifications.claim(database, "mac", viewing, now)
        notifications.acknowledge(database, "mac", [str(notice["id"]) for notice in claimed])
        return claimed


def test_a_comeback_that_spoke_raises_one_notice_that_opens_its_chat() -> None:
    from_nine()
    chat, turn = _comeback(at(10), WORDS)

    [notice] = _claimed(at(10, 1))

    assert (notice["task_id"], notice["session_id"], notice["kind"]) == (turn, chat, "message")
    assert notice["heading"] == WORDS
    assert "card_id" not in notice
    assert _claimed(at(10, 2)) == []


def test_a_silent_comeback_raises_none() -> None:
    from_nine()
    _comeback(at(10), None)

    assert _claimed(at(10, 1)) == []


def test_outside_the_users_hours_it_waits_until_they_open() -> None:
    from_nine()
    _, turn = _comeback(at(7), WORDS)

    assert _claimed(at(7, 5)) == []
    assert [notice["task_id"] for notice in _claimed(at(9))] == [turn]


def test_none_once_the_days_number_is_reached() -> None:
    config.save_rep_timezone("UTC")
    config.save_writing_first(WritingFirst(notifications_a_day=1))
    _, first = _comeback(at(10), WORDS)
    _comeback(at(11), "The Alfama has one room left.")

    assert [notice["task_id"] for notice in _claimed(at(11, 1))] == [first]


def test_each_comeback_that_speaks_notifies_and_none_while_its_chat_is_open() -> None:
    from_nine()
    _comeback(at(10), WORDS)
    assert len(_claimed(at(10, 1))) == 1

    _, later = _comeback(at(12), "The Alfama has one room left.")

    assert [notice["task_id"] for notice in _claimed(at(12, 1))] == [later]
    open_chat, _ = _comeback(at(13), "The Harbour's offer ends at two.")
    assert _claimed(at(13, 1), viewing=open_chat) == []
    assert _claimed(at(13, 2)) == []


def test_a_question_a_comeback_asks_notifies_only_in_the_users_hours() -> None:
    from_nine()
    with closing(connect()) as database:
        chat, item = chats_item(database, uuid.uuid4().hex)
        turn = came_back(database, chat, item.id, at(7))
        tasks.finish(database, turn, "waiting", now=at(7), wait_reason="answer")
        typed = asked(database, "Which hotel has the better breakfast?")
        tasks.finish(database, typed, "waiting", now=at(7), wait_reason="answer")
        database.commit()

    assert [notice["task_id"] for notice in _claimed(at(7, 5))] == [typed.id]
    assert [notice["task_id"] for notice in _claimed(at(9))] == [turn.id]


def test_the_users_own_chat_turn_that_answered_raises_none() -> None:
    from_nine()
    with closing(connect()) as database:
        typed = asked(database, "Which hotel has the better breakfast?")
        _sends(database, typed, "The Harbour's.", at(10))
        assert tasks.finish(database, typed, "completed", now=at(10))
        database.commit()

    assert _claimed(at(10, 1)) == []
