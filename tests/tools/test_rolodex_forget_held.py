"""Which Rolodex forgets wait on their card (`tool_effects.held_for_review`)."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.memory.store import MemoryStore
from atlas.store import sessions, tasks
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from atlas.store.sessions import Message
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.rolodex_forgets import takes
from atlas.tools.tool_context import RunContext
from atlas.tools.tool_effects import held_for_review

NOW = 1_800_000_000.0
ASKED = "forget that Priya has a dog"
LINES: JsonObject = {
    "action": "forget",
    "lines": ["a dog"],
    "why": "the user's ask",
    "users_word": ASKED,
}
PAGES: JsonObject = {
    "action": "forget",
    "pages": ["people/priya-shah.md"],
    "why": "the user's ask",
    "users_word": ASKED,
}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _context(database: sqlite3.Connection, trigger: str) -> ToolContext:
    sessions.create_session(database, "chat", source="chat", model="", now=NOW)
    message = sessions.add_message(database, "chat", Message("user", ASKED), now=NOW - 60)
    task = tasks.begin(
        database,
        session_id="chat",
        message_id=message,
        instruction=ASKED,
        trigger=trigger,
        toolset="chat",
        owner="test",
        now=NOW,
    )
    return ToolContext(
        "chat", MemoryStore(), database, run_state=RunContext(trigger=trigger, task=task)
    )


def test_a_forget_of_lines_the_user_asked_for_goes_at_once(database: sqlite3.Connection) -> None:
    assert not held_for_review("UpdateRolodex", LINES, _context(database, "chat"))


def test_a_forget_of_a_line_the_users_words_dont_hold_waits_on_its_card(
    database: sqlite3.Connection,
) -> None:
    beyond = {**LINES, "lines": ["a dog", "dog named Rex"]}

    assert held_for_review("UpdateRolodex", beyond, _context(database, "chat"))


def test_a_forget_of_lines_atlas_started_itself_waits_on_its_card(
    database: sqlite3.Connection,
) -> None:
    assert held_for_review("UpdateRolodex", LINES, _context(database, "event"))


def test_a_forget_of_whole_pages_waits_on_its_card_even_when_the_user_asked(
    database: sqlite3.Connection,
) -> None:
    assert held_for_review("UpdateRolodex", PAGES, _context(database, "chat"))


def test_the_cards_takes_line_lists_what_would_go_and_says_nothing_went() -> None:
    priya = (
        "---\nkind: person\nname: Priya Shah\nupdated: 2026-10-23\n---\n\n# Priya Shah\n\n"
        "- Has a dog.\n\nUncertainties: none.\n"
    )
    write([Change("people/priya-shah.md", priya)], by="atlas", why="reading")

    assert takes(["a dog"]) == "Priya Shah: “- Has a dog.”"
