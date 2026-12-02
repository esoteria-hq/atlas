"""Memory keeps out what the user said to forget from the Rolodex: no run adds a line naming a
forgotten person or company, holding one of their handles, or holding a forgotten line, so memory
is no way back
(docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md)."""

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from atlas.memory import archive, daily, heard
from atlas.memory.daily import Said
from atlas.memory.layout import Line
from atlas.memory.store import MemoryStore
from atlas.store import rolodex_forgotten as forgotten
from atlas.store import sessions
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from atlas.store.sessions import DisplayMetadata, Message
from atlas.tools.memory import recall_memory, update_memory
from atlas.tools.registry import ToolContext
from tests.api.rpc import Rpc
from tests.fakes.fake_openai import FakeOpenAI
from tests.tools.test_rolodex_page_tools import run

TOM = (
    "---\nkind: person\nname: Tom Reed\nhandles: [tom@northwind.com]\nupdated: 2026-10-23\n---\n"
    "\nUncertainties: none.\n"
)
ACME = (
    "---\nkind: company\nname: Acme Robotics\ndomains: [acme.io]\nupdated: 2026-10-23\n---\n"
    "\nUncertainties: none.\n"
)
# What Atlas tells itself when the user presses Send on a chat draft, the draft's words in it.
TOM_WAKE = (
    "[The user pressed Send on your email draft card. It went: Hi Tom, Tom Reed signs off on "
    "pricing at Northwind, right?]"
)


def _forget(database: sqlite3.Connection) -> None:
    people = [
        forgotten.of_page(TOM, "people/tom-reed.md"),
        forgotten.of_page(ACME, "companies/acme-robotics.md"),
        forgotten.of_words("moving to Lisbon"),
    ]
    forgotten.mark(database, [each for each in people if each is not None], now=1.0)


def _add(database: sqlite3.Connection, content: str) -> dict[str, object]:
    context = ToolContext("s-1", MemoryStore(), database)
    write = {"action": "write", "section": "Facts", "fact": content}
    return json.loads(asyncio.run(update_memory(write, context)))


def test_memory_adds_nothing_the_user_said_to_forget() -> None:
    with closing(connect()) as database:
        _forget(database)
        for content in (
            "Tom Reed signs off on pricing.",
            "Write to tom@northwind.com for invoices.",
            "Acme Robotics renews in March.",
            "Priya is moving to Lisbon.",
        ):
            refused = _add(database, content)
            assert refused["success"] is False, content
            assert "The user said to forget" in str(refused["error"])

        assert _add(database, "Priya signs off on pricing.")["success"] is True
        assert MemoryStore().entries("memory") == ["Priya signs off on pricing."]


def test_a_namesake_the_rolodex_keeps_may_be_named() -> None:
    with closing(connect()) as database:
        _forget(database)
        globex = TOM.replace("tom@northwind.com", "tom@globex.com")
        write(
            [Change("people/tom-reed-globex.md", globex)],
            by="user",
            why="a different Tom",
            users_word="Keep a page on Tom Reed at Globex, a different Tom",
        )

        assert _add(database, "Tom Reed at Globex buys in Q4.")["success"] is True
        assert _add(database, "Tom at tom@northwind.com.")["success"] is False


def test_a_forgotten_person_is_known_by_their_full_name_and_handles_not_a_first_name() -> None:
    with closing(connect()) as database:
        sam = TOM.replace("Tom Reed", "Sam Ortiz").replace("tom@", "sam@")
        sam = sam.replace("updated:", "other_names: [Sam, Sammy O]\nupdated:")
        marked = forgotten.of_page(sam, "people/sam-ortiz.md")
        assert marked is not None
        forgotten.mark(database, [marked], now=1.0)

        for content in ("Sam from finance approves budgets.", "Sammy likes golf."):
            assert _add(database, content)["success"] is True, content
        for content in ("Sam Ortiz signs off.", "Sammy O signs off.", "Mail sam@northwind.com."):
            assert _add(database, content)["success"] is False, content


def test_the_users_own_word_in_a_chat_keeps_it_in_memory_and_lifts_the_mark(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    with closing(connect()) as database:
        _forget(database)
    entry = {"action": "write", "section": "Facts", "fact": "Priya is moving to Lisbon."}
    said = "Remember that Priya is moving to Lisbon after all"

    alone, misquoted, kept = run(
        fake_openai,
        rpc,
        said,
        ("UpdateMemory", entry),
        ("UpdateMemory", {**entry, "users_word": "Keep everything about Lisbon"}),
        ("UpdateMemory", {**entry, "users_word": "Priya is moving to Lisbon after all"}),
    )

    assert "The user said to forget" in str(alone["error"])
    assert "own words" in str(misquoted["error"])
    assert kept["success"] is True
    assert MemoryStore().entries("memory") == ["Priya is moving to Lisbon."]
    with closing(connect()) as database:
        # The mark is lifted: any run may now keep it too.
        assert _add(database, "Priya starts in Lisbon in May.")["success"] is True


def test_the_users_word_about_something_else_keeps_nothing_they_said_to_forget() -> None:
    with closing(connect()) as database:
        _forget(database)
        sessions.create_session(database, "s-1", source="chat", model="m", now=1.0)
        said = Message("user", "Remember that Priya's birthday is in May")
        sessions.add_message(database, "s-1", said, now=1.0)
        context = ToolContext("s-1", MemoryStore(), database, trigger="chat")
        entry = {
            "action": "write",
            "section": "Facts",
            "fact": "Priya's birthday is in May; she is moving to Lisbon.",
            "users_word": "Priya's birthday is in May",
        }
        refused = json.loads(asyncio.run(update_memory(entry, context)))

        assert "The user said to forget “moving to Lisbon”" in str(refused["error"])
        assert MemoryStore().entries("memory") == []
        assert _add(database, "Priya is moving to Lisbon.")["success"] is False


@pytest.mark.parametrize("trigger", ["chat", "job", ""])
def test_work_atlas_started_has_no_users_word(trigger: str) -> None:
    with closing(connect()) as database:
        _forget(database)
        sessions.create_session(database, "s-1", source="chat", model="m", now=1.0)
        said = Message("user", "Remember that Priya is moving to Lisbon")
        sessions.add_message(database, "s-1", said, now=1.0)
        # A run with no trigger, a job, and a chat Atlas started on news it carried in.
        context = ToolContext(
            "s-1", MemoryStore(), database, memory_writes="heard", trigger=trigger
        )
        entry = {
            "action": "write",
            "section": "Facts",
            "fact": "Priya is moving to Lisbon.",
            "users_word": "Priya is moving to Lisbon",
        }
        refused = json.loads(asyncio.run(update_memory(entry, context)))

        assert "users_word is only for" in str(refused["error"])
        assert MemoryStore().entries("memory") == []


@pytest.mark.parametrize(
    "atlas_wrote",
    [
        Message("user", TOM_WAKE, display_metadata=DisplayMetadata(from_atlas=True, hidden=True)),
        Message("user", f"Earlier in this chat: {TOM_WAKE}", summary=True),
    ],
    ids=["a wake Atlas carried in", "a summary of earlier turns"],
)
def test_words_atlas_wrote_into_the_chat_are_never_the_users_word(atlas_wrote: Message) -> None:
    with closing(connect()) as database:
        _forget(database)
        sessions.create_session(database, "s-1", source="chat", model="m", now=1.0)
        sessions.add_message(database, "s-1", Message("user", "Thanks, what's next?"), now=1.0)
        sessions.add_message(database, "s-1", atlas_wrote, now=2.0)
        context = ToolContext("s-1", MemoryStore(), database, trigger="chat")
        entry = {
            "action": "write",
            "section": "Facts",
            "fact": "Tom Reed signs off on pricing.",
            "users_word": "Tom Reed signs off on pricing",
        }

        refused = json.loads(asyncio.run(update_memory(entry, context)))

        assert "own words" in str(refused["error"])
        assert MemoryStore().entries("memory") == []
        # The mark holds: no other run may keep him either.
        assert _add(database, "Tom Reed approves budgets.")["success"] is False


def test_recall_memory_leaves_out_what_the_user_dismissed_or_said_to_forget() -> None:
    said = Said("chat", "Notes on the Acme renewal", "1", "s-0", datetime.now(UTC))
    kept, forgotten_line = (
        daily.learned(line, "memory", "facts", said)
        for line in ("Acme renews in March.", "Acme renews when Tom Reed signs.")
    )
    heard_said = replace(said, status="heard", heard_from="Dana")
    dismissed = daily.learned("Acme renews in June, says Dana.", "memory", "facts", heard_said)
    daily.append([kept, forgotten_line, dismissed])
    heard.dismiss(dismissed.id)
    archive.keep([archive.Archived(Line("facts", "Acme's buyer is tom@northwind.com.", ""), 0, 1)])
    with closing(connect()) as database:
        _forget(database)
        context = ToolContext("s-1", MemoryStore(), database)

        found = json.loads(recall_memory({"query": "Acme"}, context))["facts"]

    assert [fact["fact"] for fact in found] == ["Acme renews in March."]
