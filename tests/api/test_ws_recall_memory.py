"""RecallMemory over /ws: what isn't in the prompt, from every day's learnings and Archived memory,
each fact with its date and section; distinctive words first, a short id matched as text."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from atlas.config import save_rep_timezone
from atlas.memory.layout import CHAR_LIMIT
from tests.api.memory_calls import Json, call_memory, write_entries
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture(autouse=True)
def in_kolkata(clock: MovableClock) -> None:
    save_rep_timezone("Asia/Kolkata")
    clock.now = datetime(2026, 10, 1, 6, 0, tzinfo=UTC)


def recall(fake_openai: FakeOpenAI, rpc: Rpc, **arguments: object) -> Json:
    session = rpc.call("session.create")["session_id"]
    [result] = call_memory(fake_openai, rpc, session, arguments, tool="RecallMemory")
    return result


def test_a_fact_from_an_older_days_file_is_found_with_its_date_and_section_after_a_correction(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock
) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Notes", "fact": "Lives in Delhi."},
    )
    clock.now = datetime(2026, 10, 30, 6, 0, tzinfo=UTC)
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "forget", "section": "Notes", "fact": "Lives in Delhi."},
        {"action": "write", "section": "Notes", "fact": "Lives in Mumbai."},
    )

    found = recall(fake_openai, rpc, query="where does the user live")

    assert [(f["fact"], f["date"], f["file"], f["section"]) for f in found["facts"]] == [
        ("Lives in Mumbai.", "Friday, October 30, 2026", "USER.md", "Notes"),
        ("Lives in Delhi.", "Thursday, October 1, 2026", "USER.md", "Notes"),
    ]


def test_a_line_moved_to_archived_memory_is_found_once_saying_so(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Facts", "fact": "Globex renews every spring."},
    )
    old = "Old pricing: " + "p" * (CHAR_LIMIT - 20)
    write_entries(isolated_home, "USER.md", old)
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Notes", "fact": "Covers the Nordics."},
        {"action": "write", "section": "Facts", "fact": "Initech pays " + "q" * (CHAR_LIMIT - 40)},
    )

    pricing, globex = (
        recall(fake_openai, rpc, query="old pricing"),
        recall(fake_openai, rpc, query="globex"),
    )

    assert pricing["facts"] == [
        {
            "fact": old,
            "date": None,
            "file": "USER.md",
            "section": "Notes",
            "learned": None,
            "archived": True,
        }
    ]
    [moved] = globex["facts"]
    assert (moved["fact"], moved["section"], moved["archived"]) == (
        "Globex renews every spring.",
        "Facts",
        True,
    )
    assert moved["date"] == "Thursday, October 1, 2026"


def test_a_short_id_no_word_matches_is_found_as_text(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Context", "fact": "Owns the FY26Q3 renewal push."},
    )

    found = recall(fake_openai, rpc, query="Q3")

    assert [f["fact"] for f in found["facts"]] == ["Owns the FY26Q3 renewal push."]


def test_a_short_id_is_found_as_a_whole_word_before_it_is_found_inside_other_words(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Facts", "fact": "Sells in the US and Canada."},
        {"action": "write", "section": "Facts", "fact": "The user uses HubSpot for business."},
    )

    found = recall(fake_openai, rpc, query="US")

    assert [f["fact"] for f in found["facts"]] == ["Sells in the US and Canada."]


def test_limit_caps_the_facts_and_must_be_from_one_to_fifty(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        *(
            {"action": "write", "section": "Facts", "fact": f"Account {n} renews in March."}
            for n in range(3)
        ),
    )

    two = recall(fake_openai, rpc, query="renews", limit=2)
    session = rpc.call("session.create")["session_id"]
    none, too_many, no_query = call_memory(
        fake_openai,
        rpc,
        session,
        {"query": "renews", "limit": 0},
        {"query": "renews", "limit": 51},
        {"query": " "},
        tool="RecallMemory",
    )

    assert len(two["facts"]) == 2
    assert none["error"] == too_many["error"] == "'limit' must be a whole number from 1 to 50."
    assert no_query["error"] == "'query' is required: what to look for."
