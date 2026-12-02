"""The user's own chat (`in_users_chat`), the one place a Vault login is filled: the chat's own
run on the user's newest words, carried on through their answer, Hand back or card, or by its own
helpers' reports; never a run Atlas carried on by itself in that chat after the user's turn ended
(a background command's news, a busy provider's wait, work that lost its place), nor a helper, nor
any other kind of run."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import runs, sessions, tasks
from atlas.store.db import connect
from atlas.store.sessions import DisplayMetadata, Message, ToolCall
from atlas.store.usage import Usage
from atlas.tools.registry import ToolContext
from atlas.tools.users_chat import in_users_chat

NOW = 1_800_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _chat(database: sqlite3.Connection, words: str = "Sign me in to Acme") -> tasks.Task:
    sessions.create_session(database, "chat", source="chat", model="", now=NOW)
    message = sessions.add_message(database, "chat", Message("user", words), now=NOW - 60)
    return tasks.begin(
        database,
        session_id="chat",
        message_id=message,
        instruction=words,
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
    )


def _step(database: sqlite3.Connection, tool: str) -> None:
    call = ToolCall("call-1", tool, "{}")
    sessions.add_message(database, "chat", Message("assistant", "", tool_calls=[call]), now=NOW)
    sessions.add_message(
        database, "chat", Message("tool", "{}", tool_call_id="call-1", tool_name=tool), now=NOW
    )


def _in_chat(database: sqlite3.Connection, task: tasks.Task, trigger: str = "chat") -> bool:
    found = tasks.find(database, task.id)
    return in_users_chat(ToolContext("chat", MemoryStore(), database, trigger=trigger, task=found))


def test_the_chats_run_answering_the_users_words_is_their_chat(
    database: sqlite3.Connection,
) -> None:
    task = _chat(database)
    assert _in_chat(database, task)

    _step(database, "OpenUrl")
    assert _in_chat(database, task)


def _ran(
    database: sqlite3.Connection, task: tasks.Task, ending: runs.Ending, detail: str | None
) -> None:
    """A run of the chat's work that ended `ending` (waiting on `detail`) after the user's words."""
    running = runs.begin(
        database,
        session_id="chat",
        task_id=task.id,
        trigger="chat",
        toolset="chat",
        surface=None,
        prompt_version=None,
        model="gpt-6-luna",
        now=NOW - 30,
    )
    runs.end(database, running.id, ending=ending, detail=detail, usage=Usage(), now=NOW - 10)


@pytest.mark.parametrize(
    ("ending", "detail"),
    [
        ("waiting", "background-command"),
        ("waiting", "provider"),
        ("waiting", "command"),
        ("answered", None),
        ("stopped", None),
        ("failed", "The model broke."),
    ],
)
def test_a_run_atlas_carried_on_after_the_users_turn_ended_isnt(
    database: sqlite3.Connection, ending: runs.Ending, detail: str | None
) -> None:
    task = _chat(database, "Build the site and sign in to Acme")
    _ran(database, task, ending, detail)

    _step(database, "Shell")

    assert not _in_chat(database, task)


@pytest.mark.parametrize("detail", ["answer", "sign-in", "approval"])
def test_a_run_carried_on_by_the_users_own_act_is_still_theirs(
    database: sqlite3.Connection, detail: str
) -> None:
    task = _chat(database)
    _ran(database, task, "waiting", detail)

    assert _in_chat(database, task)


def test_the_chats_run_its_own_helpers_woke_is_still_theirs(
    database: sqlite3.Connection,
) -> None:
    task = _chat(database)
    _ran(database, task, "waiting", "children")
    _ran(database, task, "waiting", "children")

    assert _in_chat(database, task)


def test_a_helpers_wake_after_atlas_carried_the_chat_on_by_itself_isnt(
    database: sqlite3.Connection,
) -> None:
    task = _chat(database)
    _ran(database, task, "answered", None)
    _ran(database, task, "waiting", "children")

    assert not _in_chat(database, task)


def test_a_helpers_wake_atlas_resumed_after_losing_its_place_isnt(
    database: sqlite3.Connection,
) -> None:
    task = _chat(database)
    _ran(database, task, "waiting", "children")
    database.execute(
        "INSERT INTO task_resumes(task_id,attempts,next_at) VALUES(?,1,?)", (task.id, NOW)
    )

    assert not _in_chat(database, task)


def test_the_chats_helper_isnt_the_users_chat(database: sqlite3.Connection) -> None:
    task = _chat(database)
    helper = tasks.begin(
        database,
        session_id="chat",
        message_id=task.message_id,
        instruction="Open Acme's sign-in page.",
        trigger="chat",
        toolset="computerUse",
        owner="test",
        parent_id=task.id,
        now=NOW,
    )

    assert not _in_chat(database, helper)


def test_a_later_quantum_of_the_users_run_is_still_theirs(database: sqlite3.Connection) -> None:
    task = _chat(database)
    _ran(database, task, "yielded", None)

    assert _in_chat(database, task)


def test_the_users_next_words_make_it_their_chat_again(database: sqlite3.Connection) -> None:
    task = _chat(database)
    _ran(database, task, "answered", None)
    sessions.add_message(database, "chat", Message("user", "The work one"), now=NOW)

    assert _in_chat(database, task)


def test_a_run_atlas_resumed_after_losing_its_place_isnt(database: sqlite3.Connection) -> None:
    task = _chat(database)
    database.execute(
        "INSERT INTO task_resumes(task_id,attempts,next_at) VALUES(?,1,?)", (task.id, NOW)
    )

    assert not _in_chat(database, task)


def test_atlas_own_words_in_the_chat_arent_the_users(database: sqlite3.Connection) -> None:
    task = _chat(database)
    sessions.add_message(
        database,
        "chat",
        Message(
            "user",
            "Acme changed its plans.",
            display_metadata=DisplayMetadata(from_atlas=True),
        ),
        now=NOW,
    )

    assert not _in_chat(database, task)


@pytest.mark.parametrize("trigger", ["job", "event", "round", "compose"])
def test_no_other_kind_of_run_is_the_users_chat(database: sqlite3.Connection, trigger: str) -> None:
    task = _chat(database)

    assert not _in_chat(database, task, trigger)
