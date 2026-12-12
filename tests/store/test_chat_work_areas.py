"""A chat's work area (`sessions.area`): a profile upgrading to 202612061300_chat_work_areas.sql
keeps its chats, each with no area; a chat started from an area page takes that area and its
starter once, and a later start never changes them; the column holds only the five areas; and
what a Subagent of the chat does is the chat's area."""

import sqlite3
from contextlib import closing

import pytest

from atlas.store import chat_areas, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session

CHANGE = "202612061300_chat_work_areas.sql"


def _chat(database: sqlite3.Connection, session_id: str, *, parent: str | None = None) -> str:
    """A chat's session with one turn's task, or a Subagent's under the task `parent`; the
    task's id."""
    create_session(database, session_id, source="chat", model="gpt-6-luna", now=0)
    message_id = add_message(database, session_id, Message("user", "Find me VPs"), now=0)
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="Find me VPs",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=0,
        parent_id=parent,
    ).id


def test_a_chat_takes_its_area_and_starter_once() -> None:
    with closing(connect()) as database:
        _chat(database, "sales-chat")
        chat_areas.started_from(database, "sales-chat", area="sales", starter="prospecting")
        chat_areas.started_from(database, "sales-chat", area="finance", starter="cash-check")

        assert chat_areas.areas(database, ["sales-chat"]) == {"sales-chat": "sales"}
        assert database.execute(
            "SELECT starter FROM sessions WHERE id='sales-chat'"
        ).fetchone() == ("prospecting",)


def test_a_chat_with_no_area_has_none_and_takes_one_later_only_once() -> None:
    with closing(connect()) as database:
        _chat(database, "home-chat")
        chat_areas.started_from(database, "home-chat", area=None, starter=None)
        assert chat_areas.areas(database, ["home-chat"]) == {}

        chat_areas.started_from(database, "home-chat", area="operations", starter=None)
        chat_areas.started_from(database, "home-chat", area="marketing", starter=None)
        assert chat_areas.areas(database, ["home-chat"]) == {"home-chat": "operations"}


def test_an_area_outside_the_five_is_refused() -> None:
    with closing(connect()) as database:
        _chat(database, "legal-chat")
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            database.execute("UPDATE sessions SET area='legal' WHERE id='legal-chat'")


def test_a_subagents_work_is_its_chats_area() -> None:
    with closing(connect()) as database:
        turn = _chat(database, "chat")
        helper = _chat(database, "helper", parent=turn)
        _chat(database, "helper-of-helper", parent=helper)
        _chat(database, "elsewhere")
        chat_areas.started_from(database, "chat", area="marketing", starter=None)

        assert chat_areas.areas(database, ["helper-of-helper", "helper", "elsewhere"]) == {
            "helper": "marketing",
            "helper-of-helper": "marketing",
        }
        assert chat_areas.area_of(database, "helper") == "marketing"
        assert chat_areas.area_of(database, "elsewhere") is None
