"""Archived memory over /ws: a line moved out of a full MEMORY.md is under Facts' Dropped with an
Undo that brings it back, room made again for it; a Preference never moves out; RecallMemory
finds a moved line; and the memory upkeep, shown the archived lines closest to the new messages,
updates one back into memory instead of adding it twice."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas.memory import archive, learnings
from atlas.memory.layout import CHAR_LIMIT, RULES, Line, Section, used
from atlas.store import memory_upkeep
from atlas.store.db import connect
from tests.api.memory_calls import call_memory, entries_on_disk, write_entries
from tests.api.rpc import Rpc
from tests.api.test_ws_memory_edits import refusal
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_memory_upkeep_call
from tests.waits import HANG_GUARD


def _filling(section: Section, fmt: Callable[[int], str], cap: int) -> list[str]:
    lines: list[str] = []
    while used("memory", [Line(section, text) for text in [*lines, fmt(len(lines))]]) <= cap:
        lines.append(fmt(len(lines)))
    return lines


FACTS = _filling(
    "facts", lambda n: f"Account {n:03} renews in March of next year, worth about $40k.", CHAR_LIMIT
)
KIDS = "Has two kids, Mira and Leo, who both start at the Oslo international school next autumn."
GLOBEX = "Globex renewed for three years at $90k a year, with a price review each spring."
NEW_FACT = "Northwind signed a two-year deal worth $120k in October."
BOARD_RULES = _filling(
    "preferences",
    lambda n: f"Never email account {n:03}'s board; I write to them myself, always.",
    RULES["preferences"].max_chars or CHAR_LIMIT,
)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"memory_upkeep", "skill_review"}}


@pytest.fixture
def session_id(rpc: Rpc) -> str:
    return rpc.call("session.create")["session_id"]


def _archived(query: str) -> list[str]:
    return [
        found["fact"]
        for found in learnings.search(query, 50, forgotten=lambda _: False)
        if found.get("archived")
    ]


def _dropped(rpc: Rpc) -> list[dict[str, object]]:
    return rpc.call("memory.files")["business"]["dropped"]


def test_every_archived_section_is_available_to_forget_even_beyond_the_dropped_list(
    rpc: Rpc,
) -> None:
    lines = [Line("facts", fact) for fact in FACTS[:25]] + [
        Line("notes", "Lives in Oslo."),
        Line("context", "Preparing the Northwind renewal."),
        Line("how_you_sell", "What we sell: Logistics software"),
    ]
    archive.keep([archive.Archived(line, 0, i + 1) for i, line in enumerate(lines)])

    files = rpc.call("memory.files")
    assert {entry["text"] for entry in files["archived"]} == {line.text for line in lines}
    note = next(entry for entry in files["archived"] if entry["text"] == "Lives in Oslo.")
    assert note["file"] == "about"
    assert note["undo"]
    forgotten = rpc.call("memory.forget", {"text": note["text"]})
    assert forgotten["still_in"] == []
    assert all(entry["text"] != note["text"] for entry in rpc.call("memory.files")["archived"])


def test_undo_brings_a_line_moved_to_archived_memory_back_and_makes_room_again(
    rpc: Rpc, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", *FACTS)
    rpc.call("memory.add_line", {"file": "business", "text": NEW_FACT})
    [moved] = _dropped(rpc)
    assert (moved["text"], moved["why"]) == (FACTS[0], "archived")

    rpc.call("memory.restore", {"undo": moved["undo"]})

    assert entries_on_disk(isolated_home, "MEMORY.md") == [FACTS[0], *FACTS[2:], NEW_FACT]
    assert [(d["text"], d["why"]) for d in _dropped(rpc)] == [(FACTS[1], "archived")]
    assert _archived("Account") == [FACTS[1]]
    assert rpc.call("memory.files")["business"]["lines"][0]["text"] == FACTS[0]


def test_a_new_rule_on_what_atlas_knows_never_moves_an_older_rule_out(
    rpc: Rpc, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", *(Line("preferences", r) for r in BOARD_RULES))

    rule = "Never email the board; anything for them goes via me first, always."

    assert refusal(rpc, "memory.add_line", {"file": "preferences", "text": rule}) == "full"
    assert entries_on_disk(isolated_home, "MEMORY.md") == BOARD_RULES
    assert _dropped(rpc) == []
    assert _archived("board") == []


def test_recall_memory_finds_a_line_in_archived_memory(
    fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", KIDS, *FACTS[1:])
    rpc.call("memory.add_line", {"file": "business", "text": NEW_FACT})

    [found] = call_memory(fake_openai, rpc, session_id, {"query": "kids"}, tool="RecallMemory")

    assert KIDS not in entries_on_disk(isolated_home, "MEMORY.md")
    assert found["facts"] == [
        {
            "fact": KIDS,
            "date": None,
            "file": "MEMORY.md",
            "section": "Facts",
            "learned": None,
            "archived": True,
        }
    ]


def _until(happened: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen in {HANG_GUARD:.0f}s")
        time.sleep(0.02)


def _checked(clock: MovableClock) -> None:
    def checked() -> bool:
        with closing(connect()) as database:
            return memory_upkeep.checked_at(database) == clock.now.timestamp()

    _until(checked, "the upkeep's check")


def _message_id(words: str) -> int:
    with closing(connect()) as database:
        row = database.execute(
            "SELECT id FROM messages WHERE role = 'user' AND content LIKE ? ORDER BY id DESC",
            (f"%{words}%",),
        ).fetchone()
    assert row is not None, words
    return int(row[0])


def test_a_moved_out_fact_said_again_is_updated_back_into_memory_not_added_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", KIDS, *FACTS[1:])
    rpc.call("memory.add_line", {"file": "business", "text": NEW_FACT})
    rpc.call("memory.add_line", {"file": "business", "text": GLOBEX})
    assert [d["text"] for d in _dropped(rpc)] == [FACTS[1], KIDS]
    _checked(clock)
    chat = rpc.call("session.create")["session_id"]
    fake_openai.reply("Noted.")
    rpc.submit(chat, "Account 001 renewed early, in February, for $55k")
    updated = "Account 001 renewed in Feb 2027 for $55k; March before."
    fake_openai.reply(
        {
            "learnings": [
                {
                    "kind": "fact",
                    "section": "facts",
                    "scope": "always",
                    "change": "update",
                    "line": updated,
                    "replaces": "Account 001 renews in March",
                    "words": "Account 001 renewed early, in February, for $55k",
                    "message_id": _message_id("Account 001 renewed early"),
                    "inferred": False,
                    "about": None,
                    "about_kind": None,
                }
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    _until(lambda: FACTS[1] not in _archived("Account 001"), "the line out of Archived memory")

    [upkeep] = [body for body in fake_openai.side_requests if is_memory_upkeep_call(body)]
    sent = json.loads(upkeep["input"][0]["content"])
    assert [shown["line"] for shown in sent["Archived memory"]] == [FACTS[1]]
    held = entries_on_disk(isolated_home, "MEMORY.md")
    assert held.count(updated) == 1
    assert FACTS[1] not in held
    assert [d["text"] for d in _dropped(rpc)][:2] == [FACTS[2], FACTS[1]]
