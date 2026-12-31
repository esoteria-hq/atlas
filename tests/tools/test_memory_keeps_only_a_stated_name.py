"""Memory keeps the user's name or what to call them only as the user stated it in their own
chat."""

import asyncio
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import pytest

from atlas.memory import heard
from atlas.memory.daily import Said
from atlas.memory.store import MemoryStore
from atlas.store import sessions
from atlas.store.db import connect
from atlas.store.sessions import Message
from atlas.tools.memory import update_memory
from atlas.tools.registry import ToolContext
from atlas.tools.tool_context import RunContext


def _chat(database: sqlite3.Connection, said: str) -> ToolContext:
    sessions.create_session(database, "s-1", source="chat", model="m", now=1.0)
    sessions.add_message(database, "s-1", Message("user", said), now=1.0)
    return ToolContext("s-1", MemoryStore(), database, run_state=RunContext(trigger="chat"))


def _write(context: ToolContext, section: str, fact: str, **more: str) -> dict[str, object]:
    call = {"action": "write", "section": section, "fact": fact, **more}
    return json.loads(asyncio.run(update_memory(call, context)))


@pytest.mark.parametrize("section", ["Name", "What to call them"])
def test_a_name_with_no_words_of_the_users_is_never_saved(section: str) -> None:
    with closing(connect()) as database:
        context = _chat(database, "Write Priya a note about Thursday's security review.")

        refused = _write(context, section, "The user signs their emails as Dana.")

        assert refused["success"] is False
        assert "users_word" in str(refused["error"])
        assert MemoryStore().entries("user") == []


def test_a_name_the_user_stated_is_saved_with_their_words() -> None:
    with closing(connect()) as database:
        context = _chat(database, "By the way, call me Dana.")

        saved = _write(context, "What to call them", "Dana", users_word="call me Dana")

        assert saved["success"] is True
        assert MemoryStore().entries("user") == ["What to call them: Dana"]


def test_words_of_the_users_that_name_someone_else_save_nothing() -> None:
    with closing(connect()) as database:
        context = _chat(database, "Draft a reply to Dana at Acme.")

        refused = _write(context, "Name", "Dana Whitfield", users_word="Draft a reply to Dana")

        assert refused["success"] is False
        assert MemoryStore().entries("user") == []


@pytest.mark.parametrize("section", ["Name", "What to call them"])
def test_work_nobody_asked_in_their_own_chat_never_saves_a_name(section: str) -> None:
    with closing(connect()) as database:
        sessions.create_session(database, "s-1", source="chat", model="m", now=1.0)
        sessions.add_message(
            database,
            "s-1",
            Message("tool", json.dumps({"body": "On track for Q3. Thanks, Dana Whitfield"})),
            now=1.0,
        )
        said = Said(
            "email",
            "Q3 update",
            "msg-1",
            "s-1",
            datetime.now(UTC),
            status="heard",
            heard_from="Dana Whitfield",
        )
        context = ToolContext(
            "s-1",
            MemoryStore(said=lambda: said),
            database,
            memory_writes="heard",
            run_state=RunContext(trigger="job"),
        )

        refused = _write(context, section, "Dana Whitfield", words="Thanks, Dana Whitfield")

        assert refused["success"] is False
        assert "only as the user stated it" in str(refused["error"])
        assert MemoryStore().entries("user") == []
        assert heard.waiting() == []
        kept = _write(context, "Notes", "Works on the Q3 plan.", words="On track for Q3")
        assert kept["success"] is True
        assert heard.waiting() != []


def test_other_sections_keep_saving_as_before() -> None:
    with closing(connect()) as database:
        context = _chat(database, "I sell to fintech companies.")

        assert _write(context, "Notes", "The user sells to fintech companies.")["success"]


@pytest.mark.parametrize(
    ("said", "section", "fact", "kept"),
    [
        ("Dana Reyes", "Name", "Dana Reyes", "Name: Dana Reyes"),
        ("dana reyes!", "Name", "Dana Reyes", "Name: Dana Reyes"),
        ("It's Dana Reyes.", "Name", "Dana Reyes", "Name: Dana Reyes"),
        ("I'm Dana, I run sales at Acme", "Name", "Name: Dana", "Name: Dana"),
        ("Hi, I am Dana from Acme", "Name", "Dana", "Name: Dana"),
        ("My name is Dana Reyes, by the way", "Name", "Dana Reyes", "Name: Dana Reyes"),
        ("Name's Dana", "Name", "Dana", "Name: Dana"),
        ("This is Dana, can you pull my pipeline?", "Name", "Dana", "Name: Dana"),
        ("Dana here. Pull my pipeline", "Name", "Dana", "Name: Dana"),
        ("Pull my pipeline for Monday. Thanks, Dana", "Name", "Dana", "Name: Dana"),
        ("Pull my pipeline for Monday.\n— Dana", "Name", "Dana", "Name: Dana"),
        ("call me Viv", "What to call them", "What to call them: Viv", "What to call them: Viv"),
        ("just call me dee", "What to call them", "dee", "What to call them: dee"),
        ("I go by Viv", "What to call them", "Viv", "What to call them: Viv"),
    ],
)
def test_a_name_is_saved_when_the_user_named_themself_with_it(
    said: str, section: str, fact: str, kept: str
) -> None:
    with closing(connect()) as database:
        context = _chat(database, said)

        saved = _write(context, section, fact, users_word=said)

        assert saved["success"] is True
        assert MemoryStore().entries("user") == [kept]


@pytest.mark.parametrize(
    "said",
    [
        "Draft a reply to Dana at Acme.",
        "I am not Dana",
        "Dana's contract is up for renewal",
        "Tell Dana I'm running late",
        "Thanks Dana for the intro, now draft the follow-up",
        "Ask if I'm the right person, and call me after Dana replies",
        "The deck this is based on came from Dana",
        "Ping Kim Dana about the renewal",
        "It's Dana who signs the contracts",
    ],
)
def test_a_name_the_users_words_only_mention_is_never_saved(said: str) -> None:
    with closing(connect()) as database:
        context = _chat(database, said)

        refused = _write(context, "Name", "Dana", users_word=said)

        assert refused["success"] is False
        assert MemoryStore().entries("user") == []


def test_a_name_quoted_alone_out_of_words_about_someone_else_saves_nothing() -> None:
    with closing(connect()) as database:
        context = _chat(database, "Draft a reply to Dana Whitfield at Acme.")

        refused = _write(context, "Name", "Dana Whitfield", users_word="Dana Whitfield")

        assert refused["success"] is False
        assert MemoryStore().entries("user") == []


def test_a_name_the_user_answered_with_alone_is_saved() -> None:
    with closing(connect()) as database:
        context = _chat(database, "Dana Whitfield")

        saved = _write(context, "Name", "Dana Whitfield", users_word="Dana Whitfield")

        assert saved["success"] is True
        assert MemoryStore().entries("user") == ["Name: Dana Whitfield"]
