"""Remove and Forget on What Atlas knows over /ws (.scratch/atlas-memory/spec.md, Remove and Forget;
docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md): Remove takes a line out and
Undo puts it back exactly; Forget purges the words from every store that holds them, the memory
log keeping only that something was forgotten, and keeps a "don't relearn" marker the user sees
and can remove. Neither the memory upkeep nor the `memory` tool learns a marked topic again, an
upkeep pass under way when the user forgets leaves it forgotten, and a chat that had the line in
its prompt is told not to use it."""

import errno
import json
import os
import subprocess
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.memory import daily, heard
from atlas.memory.daily import Said
from atlas.store import memory_upkeep, rolodex_notes
from atlas.store.db import connect
from atlas.store.rolodex_pages import Change, write
from atlas.store.rolodex_top_block import parse_top_block, split_page
from tests.api.corrections_while_held import Handed, correct_while_held
from tests.api.memory_calls import call_memory, entries_on_disk, memory_file, write_entries
from tests.api.rpc import Json, Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.fakes.side_calls import is_memory_upkeep_call
from tests.waits import HANG_GUARD

LISBON = "Priya is moving to Lisbon in May."
PRIYA_PAGE = (
    "---\nkind: person\nname: Priya Shah\nhandles: [priya@acme.com]\nupdated: 2026-10-09\n---\n"
    "\n# Priya Shah\n\nWorks on pricing at Acme.\n\nPriya is moving to Lisbon in May (you said).\n"
    "\nUncertainties: none.\n"
)


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"memory_upkeep", "skill_review"}}


def _until(happened: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not happened():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not happen in {HANG_GUARD:.0f}s")
        time.sleep(0.02)


def _checked(clock: MovableClock) -> None:
    def looked() -> bool:
        with closing(connect()) as database:
            return memory_upkeep.checked_at(database) == clock.now.timestamp()

    _until(looked, "the upkeep's check")


def _read_to(session_id: str) -> int | None:
    with closing(connect()) as database:
        row = database.execute(
            "SELECT read_to FROM memory_upkeep_read WHERE session_id = ?", (session_id,)
        ).fetchone()
    return None if row is None else int(row[0])


def _said(words: str) -> int:
    with closing(connect()) as database:
        row = database.execute(
            "SELECT id FROM messages WHERE role = 'user' AND content LIKE ? ORDER BY id DESC",
            (f"%{words}%",),
        ).fetchone()
    assert row is not None, words
    return int(row[0])


def _learning(words: str, line: str, *, kind: str = "fact", section: str = "facts") -> Json:
    return {
        "kind": kind,
        "section": section,
        "scope": "always",
        "change": "add",
        "line": line,
        "replaces": None,
        "words": words,
        "message_id": _said(words),
        "inferred": False,
        "about": None,
        "about_kind": None,
    }


def _chat(fake_openai: FakeOpenAI, rpc: Rpc, session_id: str, text: str) -> None:
    fake_openai.reply("Noted.")
    rpc.submit(session_id, text)


def _stores_holding(home: Path, word: str) -> list[str]:
    """Every store whose text holds `word`, case aside: the memory files, Archived memory, the
    daily files, the memory log, the Rolodex's files and every commit of its history, and its
    notes."""
    found: list[str] = []
    texts = {
        "USER.md": memory_file(home, "USER.md"),
        "MEMORY.md": memory_file(home, "MEMORY.md"),
        "archived memory": paths.archived_memory_file(),
        "memory log": paths.memory_log_file(),
    }
    for name, path in texts.items():
        if path.exists() and word.casefold() in path.read_text().casefold():
            found.append(name)
    if any(word.casefold() in day.read_text().casefold() for day in paths.daily_dir().glob("*")):
        found.append("daily files")
    rolodex = paths.rolodex_dir()
    pages = [p for p in rolodex.rglob("*.md") if ".git" not in p.parts] if rolodex.exists() else []
    if any(word.casefold() in page.read_text().casefold() for page in pages):
        found.append("rolodex pages")
    if (rolodex / ".git").exists():
        history = subprocess.run(
            ["git", "-C", str(rolodex), "log", "--all", "-p"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        if word.casefold() in history.casefold():
            found.append("rolodex history")
    with closing(connect()) as database:
        notes = database.execute("SELECT claim || ' ' || words FROM rolodex_notes").fetchall()
    if any(word.casefold() in str(note[0]).casefold() for note in notes):
        found.append("rolodex notes")
    return found


def _priya_everywhere(rpc: Rpc, home: Path) -> None:
    """The fact in every store: Facts (said on What Atlas knows, so in the daily file and the
    log), Archived memory, Heard, a Rolodex page and a Rolodex note."""
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    archived = {
        "target": "memory",
        "section": "facts",
        "text": "Priya moves to Lisbon after the Acme renewal.",
        "evidence": "",
        "at": 0,
        "moved_at": 1.0,
    }
    paths.archived_memory_file().write_text(json.dumps(archived) + "\n")
    said = Said("email", "Priya told me she's moving to Lisbon", None, None, datetime.now(UTC))
    heard.hear("user", "Is helping Priya move to Lisbon.", None, said)
    write(
        [Change("people/priya-shah.md", PRIYA_PAGE)],
        by="user",
        why="kept",
        users_word="Keep a page on Priya Shah",
    )
    with closing(connect()) as database:
        rolodex_notes.leave(
            database,
            about="people/priya-shah.md",
            kind="person",
            claim="Priya is moving to Lisbon",
            words="Priya is moving to Lisbon in May",
            source="chat",
            left_by="users_run",
            now=1.0,
        )
    assert set(_stores_holding(home, "Lisbon")) >= {
        "MEMORY.md",
        "archived memory",
        "daily files",
        "memory log",
        "rolodex pages",
        "rolodex notes",
    }


def test_remove_then_undo_puts_the_line_back_exactly(rpc: Rpc, isolated_home: Path) -> None:
    rpc.call("memory.add_line", {"file": "about", "text": "Coaches Maya's soccer team."})
    rpc.call("memory.add_line", {"file": "about", "text": "Lives in Pune."})
    before = memory_file(isolated_home, "USER.md").read_text()

    undo = rpc.call("memory.remove_line", {"file": "about", "text": "Coaches Maya's soccer team."})
    assert entries_on_disk(isolated_home, "USER.md") == ["Lives in Pune."]
    rpc.call("memory.restore", {"undo": undo["undo"]})

    assert memory_file(isolated_home, "USER.md").read_text() == before
    removes = [json.loads(line)["op"] for line in paths.memory_log_file().read_text().splitlines()]
    assert removes.count("remove") == 1


def test_recall_memory_finds_no_line_the_user_removed_until_they_undo(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    soccer = "Coaches Maya's soccer team."
    rpc.call("memory.add_line", {"file": "about", "text": soccer})
    session = rpc.call("session.create")["session_id"]

    undo = rpc.call("memory.remove_line", {"file": "about", "text": soccer})["undo"]
    removed = call_memory(fake_openai, rpc, session, {"query": "soccer"}, tool="RecallMemory")
    rpc.call("memory.restore", {"undo": undo})
    undone = call_memory(fake_openai, rpc, session, {"query": "soccer"}, tool="RecallMemory")

    assert removed == [{"success": True, "facts": []}]
    assert [fact["fact"] for fact in undone[0]["facts"]] == [soccer]
    assert entries_on_disk(isolated_home, "USER.md") == [soccer]


def test_after_forget_the_words_are_in_no_store_and_the_marker_is_shown(
    rpc: Rpc, isolated_home: Path
) -> None:
    _priya_everywhere(rpc, isolated_home)
    logged = len(paths.memory_log_file().read_text().splitlines())

    forgot = rpc.call("memory.forget", {"text": LISBON})

    assert forgot["still_in"] == []
    assert _stores_holding(isolated_home, "Lisbon") == []
    assert heard.waiting() == []
    # The log keeps every change, those about the line saying only that something was forgotten.
    log_lines = [json.loads(line) for line in paths.memory_log_file().read_text().splitlines()]
    assert len(log_lines) >= logged
    assert "forget" in {line["op"] for line in log_lines}
    markers = rpc.call("memory.markers")["markers"]
    assert [marker["topic"] for marker in markers] == [forgot["marker"]["topic"]]
    assert "Lisbon" in forgot["marker"]["topic"]


def test_forget_takes_every_earlier_wording_of_the_line_too(rpc: Rpc, isolated_home: Path) -> None:
    # More edits than a line's evidence names earlier learnings for (EARLIER_KEPT).
    cities = ["Pune", "Thane", "Nashik", "Nagpur", "Mumbai"]
    rpc.call("memory.add_line", {"file": "about", "text": "Lives in Pune."})
    for was, now in zip(cities, cities[1:], strict=False):
        rpc.call(
            "memory.fix_line",
            {"file": "about", "line": f"Lives in {was}.", "to": f"Lives in {now}."},
        )

    forgot = rpc.call("memory.forget", {"text": "Lives in Mumbai."})

    trail = json.dumps(rpc.call("trail.list", {"limit": 200})["records"])
    for wording in cities:
        assert wording not in trail, f"What Atlas did still shows “{wording}”"
        assert _stores_holding(isolated_home, wording) == [], wording
    assert forgot["still_in"] == []


def _lived_in(rpc: Rpc, *cities: str) -> None:
    rpc.call("memory.add_line", {"file": "about", "text": f"Lives in {cities[0]}."})
    for was, now in zip(cities, cities[1:], strict=False):
        rpc.call(
            "memory.fix_line",
            {"file": "about", "line": f"Lives in {was}.", "to": f"Lives in {now}."},
        )


def test_forget_keeps_one_marker_covering_every_wording_the_line_had(rpc: Rpc) -> None:
    _lived_in(rpc, "Pune", "Mumbai")

    forgot = rpc.call("memory.forget", {"text": "Lives in Mumbai."})
    again = rpc.call("memory.forget", {"text": "Lives in Mumbai."})

    [marker] = rpc.call("memory.markers")["markers"]
    assert marker["topic"] == "Lives Mumbai"
    assert marker["topics"] == ["Lives Mumbai", "Lives Pune"]
    assert forgot["marker"] == again["marker"] == marker


def test_the_memory_tool_refuses_an_earlier_wording_of_a_forgotten_line(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    _lived_in(rpc, "Pune", "Mumbai")
    rpc.call("memory.forget", {"text": "Lives in Mumbai."})
    session = rpc.call("session.create")["session_id"]

    [refused] = call_memory(
        fake_openai, rpc, session, {"action": "write", "section": "Facts", "fact": "Lives in Pune."}
    )

    assert refused["success"] is False
    assert entries_on_disk(isolated_home, "MEMORY.md") == []


def test_the_upkeep_does_not_learn_an_earlier_wording_back_from_an_old_chat(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    _checked(clock)
    chat = rpc.call("session.create")["session_id"]
    _chat(fake_openai, rpc, chat, "I live in Pune. I'm Vivek")
    _lived_in(rpc, "Pune", "Mumbai")
    rpc.call("memory.forget", {"text": "Lives in Mumbai."})
    fake_openai.reply(
        {
            "learnings": [
                _learning("I live in Pune", "Lives in Pune."),
                _learning("I'm Vivek", "Vivek", kind="about_user", section="name"),
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    _until(lambda: entries_on_disk(isolated_home, "USER.md") != [], "the rest learned")

    assert entries_on_disk(isolated_home, "MEMORY.md") == []
    assert "Pune" not in json.dumps(entries_on_disk(isolated_home, "USER.md"))
    [upkeep] = [body for body in fake_openai.side_requests if is_memory_upkeep_call(body)]
    assert "Lives Pune" in json.dumps(upkeep, ensure_ascii=False)


def test_forget_from_an_earlier_wording_takes_every_later_one_too(
    rpc: Rpc, isolated_home: Path
) -> None:
    cities = ["Pune", "Thane", "Mumbai"]
    _lived_in(rpc, *cities)

    forgot = rpc.call("memory.forget", {"text": "Lives in Pune."})
    again = rpc.call("memory.forget", {"text": "Lives in Pune."})

    trail = json.dumps(rpc.call("trail.list", {"limit": 200})["records"])
    for wording in cities:
        assert wording not in trail, f"What Atlas did still shows “{wording}”"
        assert _stores_holding(isolated_home, wording) == [], wording
    assert forgot["still_in"] == again["still_in"] == []
    [marker] = rpc.call("memory.markers")["markers"]
    assert marker["topics"] == ["Lives Pune", "Lives Thane", "Lives Mumbai"]
    assert forgot["marker"] == again["marker"] == marker


def test_a_removed_marker_lets_atlas_learn_the_topic_again(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    marker = rpc.call("memory.forget", {"text": LISBON})["marker"]
    session = rpc.call("session.create")["session_id"]
    entry = {"action": "write", "section": "Facts", "fact": "Priya moves to Lisbon in May."}
    [refused] = call_memory(fake_openai, rpc, session, entry)
    assert refused["success"] is False

    rpc.call("memory.remove_marker", {"id": marker["id"]})

    assert rpc.call("memory.markers")["markers"] == []
    [kept] = call_memory(fake_openai, rpc, session, entry)
    assert kept["success"] is True
    assert entries_on_disk(isolated_home, "MEMORY.md") == ["Priya moves to Lisbon in May."]


def test_forgetting_while_an_upkeep_pass_is_about_to_save_it_leaves_it_forgotten(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    _checked(clock)
    chat = rpc.call("session.create")["session_id"]
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    _chat(fake_openai, rpc, chat, "Priya is moving to Lisbon, she told me today")
    hold = Hold()
    learned = {"learnings": [_learning("Priya is moving to Lisbon", "Priya is moving to Lisbon")]}
    fake_openai.reply(hold, learned, when=is_memory_upkeep_call)
    clock.now += timedelta(hours=1)
    hold.wait_reached()

    rpc.call("memory.forget", {"text": LISBON})
    hold.release()
    _until(lambda: _read_to(chat) is not None, "the pass recording how far it read")

    assert entries_on_disk(isolated_home, "MEMORY.md") == []
    assert "daily files" not in _stores_holding(isolated_home, "Lisbon")


def test_a_later_message_repeating_the_forgotten_fact_is_not_learned_again(
    fake_openai: FakeOpenAI, rpc: Rpc, clock: MovableClock, isolated_home: Path
) -> None:
    _checked(clock)
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    topic = rpc.call("memory.forget", {"text": LISBON})["marker"]["topic"]
    chat = rpc.call("session.create")["session_id"]
    _chat(fake_openai, rpc, chat, "Remember that Priya is moving to Lisbon in May. I'm Vivek")
    fake_openai.reply(
        {
            "learnings": [
                _learning("Priya is moving to Lisbon in May", "Priya is moving to Lisbon in May"),
                _learning("I'm Vivek", "Vivek", kind="about_user", section="name"),
            ]
        },
        when=is_memory_upkeep_call,
    )

    clock.now += timedelta(hours=1)
    _until(lambda: entries_on_disk(isolated_home, "USER.md") != [], "the rest learned")

    assert entries_on_disk(isolated_home, "MEMORY.md") == []
    assert "daily files" not in _stores_holding(isolated_home, "Lisbon")
    [upkeep] = [body for body in fake_openai.side_requests if is_memory_upkeep_call(body)]
    assert topic in json.dumps(upkeep, ensure_ascii=False)


def test_a_chat_that_had_the_line_loaded_no_longer_reads_it_on_its_next_turn(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path
) -> None:
    write_entries(isolated_home, "MEMORY.md", LISBON, "Acme renews in March.")
    loaded = rpc.call("session.create")["session_id"]
    _chat(fake_openai, rpc, loaded, "Who renews in March?")
    began = json.dumps(fake_openai.requests[-1], ensure_ascii=False)

    assert rpc.call("memory.forget", {"text": LISBON})["still_in"] == []
    _chat(fake_openai, rpc, loaded, "And who else?")
    after = json.dumps(fake_openai.requests[-1], ensure_ascii=False)

    assert f"- {LISBON}" in began
    assert "Lisbon" not in after
    # Its prompt is built again from memory as it is now, and its own messages stay.
    assert "- Acme renews in March." in after and "Who renews in March?" in after


def test_a_turn_going_when_the_line_is_forgotten_is_told_and_the_next_turn_no_longer_reads_it(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path, handed: Handed
) -> None:
    write_entries(isolated_home, "MEMORY.md", LISBON, "Acme renews in March.")
    going = rpc.call("session.create")["session_id"]
    hold = Hold()
    fake_openai.reply("Acme ", hold, "renews in March.")
    fake_openai.reply("Nobody else.")
    rpc.call("prompt.submit", {"session_id": going, "text": "Who renews in March?"})
    hold.wait_reached()

    topic = rpc.call("memory.forget", {"text": LISBON})["marker"]["topic"]
    correct_while_held(rpc, going, "And who else?", hold, handed)
    rpc.events_until_complete(session_id=going)
    told = json.dumps(fake_openai.requests[-1], ensure_ascii=False)
    _chat(fake_openai, rpc, going, "Thanks")

    # The turn finishes on the prompt it began with, told not to use the line.
    assert f"forget what you knew about “{topic}”" in told
    assert LISBON not in json.dumps(fake_openai.requests[-1], ensure_ascii=False)


def test_forgetting_a_name_leaves_every_other_line_that_mentions_it(
    rpc: Rpc, isolated_home: Path
) -> None:
    rpc.call("memory.add_line", {"file": "about", "text": "Name: Vivek"})
    rpc.call("memory.add_line", {"file": "about", "text": "Vivek coaches Maya's soccer team."})
    page = PRIYA_PAGE.replace("Works on pricing at Acme.", "Met Vivek at the Acme offsite.")
    write([Change("people/priya-shah.md", page)], by="user", why="kept", users_word="Keep Priya")

    forgot = rpc.call("memory.forget", {"text": "Name: Vivek"})

    assert forgot["still_in"] == []
    assert entries_on_disk(isolated_home, "USER.md") == ["Vivek coaches Maya's soccer team."]
    assert (
        "Met Vivek at the Acme offsite."
        in (paths.rolodex_dir() / "people/priya-shah.md").read_text()
    )


def test_forgetting_a_symbol_leaves_unrelated_rolodex_pages_and_history(rpc: Rpc) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": "😊"})
    write(
        [Change("people/priya-shah.md", PRIYA_PAGE)], by="user", why="kept", users_word="Keep Priya"
    )
    before = (paths.rolodex_dir() / "people/priya-shah.md").read_text()

    assert rpc.call("memory.forget", {"text": "😊"})["still_in"] == []

    after = (paths.rolodex_dir() / "people/priya-shah.md").read_text()
    assert (
        parse_top_block(after, "people/priya-shah.md").fields
        == parse_top_block(before, "people/priya-shah.md").fields
    )
    assert split_page(after)[1] == split_page(before)[1]
    history = subprocess.run(
        ["git", "-C", str(paths.rolodex_dir()), "log", "--all", "-p"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "Priya is moving to Lisbon in May" in history


def test_undo_from_before_forget_cannot_restore_the_forgotten_words(
    rpc: Rpc, isolated_home: Path
) -> None:
    from tests.api.rpc import RpcError

    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    undo = rpc.call("memory.remove_line", {"file": "business", "text": LISBON})["undo"]
    rpc.call("memory.forget", {"text": LISBON})

    with pytest.raises(RpcError, match="changed"):
        rpc.call("memory.restore", {"undo": undo})

    assert entries_on_disk(isolated_home, "MEMORY.md") == []


def test_forgetting_a_line_leaves_a_line_that_only_once_read_like_it(
    rpc: Rpc, isolated_home: Path
) -> None:
    was = "The user's manager is Sam Lee at Acme."
    now = "The user's manager is Priya Shah."
    rpc.call("memory.add_line", {"file": "business", "text": was})
    rpc.call("memory.fix_line", {"file": "business", "line": was, "to": now})
    rpc.call("memory.add_line", {"file": "business", "text": "Sam Lee manages the Acme account."})

    forgot = rpc.call("memory.forget", {"text": "Sam Lee manages the Acme account."})

    assert entries_on_disk(isolated_home, "MEMORY.md") == [now]
    assert forgot["marker"]["topics"] == ["Sam Lee manages Acme"]
    assert forgot["still_in"] == []


def test_a_line_with_a_time_in_it_is_forgotten_by_all_its_words(
    rpc: Rpc, isolated_home: Path
) -> None:
    standup = "The user's standup with Priya is at 9:30 on Fridays."
    others = [
        "Pipeline review is at 14:30 every Friday.",
        "The quarter's quota is 30 deals, counted each Friday.",
    ]
    for line in (standup, *others):
        rpc.call("memory.add_line", {"file": "business", "text": line})

    forgot = rpc.call("memory.forget", {"text": standup})

    assert entries_on_disk(isolated_home, "MEMORY.md") == others
    assert "Priya" in forgot["marker"]["topic"]


def test_forget_takes_the_words_out_of_where_another_learning_came_from(
    rpc: Rpc, isolated_home: Path
) -> None:
    """An email's subject, a window's title and its address are kept with a learning: the words
    go from them, and the learning stays."""
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    at = datetime.now(UTC)
    email = Said(
        "email", "our pricing is now $50 a seat", "m-1", None, at, to="Raj", subject=LISBON
    )
    window = Said(
        "glance",
        "we only do annual contracts now",
        "g-1",
        None,
        at,
        app="Google Docs",
        title=f"{LISBON} - Google Docs",
        url="https://docs.example.com/priya-moving-to-lisbon-in-may",
    )
    daily.append(
        [
            daily.learned("Pricing is $50 a seat.", "memory", "facts", email),
            daily.learned("Only annual contracts.", "memory", "facts", window),
        ]
    )

    forgot = rpc.call("memory.forget", {"text": LISBON})

    assert forgot["still_in"] == []
    assert _stores_holding(isolated_home, "Lisbon") == []
    said = {each.learning: each.said for each in daily.newest_first()}
    pricing, annual = said["Pricing is $50 a seat."], said["Only annual contracts."]
    assert (pricing.words, pricing.to, pricing.subject) == (email.words, "Raj", None)
    assert (annual.words, annual.app, annual.title, annual.url) == (
        window.words,
        "Google Docs",
        None,
        None,
    )


def test_forget_says_forgotten_when_only_the_files_own_guidance_reads_like_the_line(
    rpc: Rpc, isolated_home: Path
) -> None:
    insurance = "The user sells long-term care insurance."
    rpc.call("memory.add_line", {"file": "business", "text": insurance})

    forgot = rpc.call("memory.forget", {"text": insurance})

    assert entries_on_disk(isolated_home, "MEMORY.md") == []
    assert forgot["still_in"] == []


def test_forget_says_forgotten_when_only_where_another_line_came_from_reads_like_it(
    rpc: Rpc, isolated_home: Path
) -> None:
    said = Said(
        "email", "Renewal is due in March", "m-1", None, datetime.now(UTC), "heard", "Dana Smith"
    )
    heard.hear("memory", "The renewal is due in March.", None, said)
    [waiting] = rpc.call("memory.files")["learned"]["heard"]
    rpc.call("memory.keep_heard", {"key": waiting["key"]})
    rpc.call("memory.add_line", {"file": "business", "text": "Dana prefers email."})

    forgot = rpc.call("memory.forget", {"text": "Dana prefers email."})

    assert entries_on_disk(isolated_home, "MEMORY.md") == ["The renewal is due in March."]
    assert forgot["still_in"] == []


def test_forget_takes_the_words_out_of_a_memory_files_kept_copies(
    rpc: Rpc, isolated_home: Path
) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    converted = memory_file(isolated_home, "MEMORY.md.bak.1794842953")
    converted.write_text(f"{LISBON}\n§\nAcme renews in March.\n")
    drifted = memory_file(isolated_home, "MEMORY.md.bak.1794842954")
    drifted.write_text(f"# MEMORY.md\n## Facts\n- {LISBON} <!-- on=2026-11-01 in=chat by=you -->\n")
    other = memory_file(isolated_home, "USER.md.bak.1794842953")
    other.write_text("Lives in Pune.\n")

    forgot = rpc.call("memory.forget", {"text": LISBON})

    assert forgot["still_in"] == []
    assert converted.read_text() == "§\nAcme renews in March.\n"
    assert drifted.read_text() == "# MEMORY.md\n## Facts\n"
    assert other.read_text() == "Lives in Pune.\n"


def test_a_memory_file_that_cant_be_written_is_named_and_the_next_forget_finishes(
    rpc: Rpc, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    replace = os.replace

    def full(source: str, target: str) -> None:
        if Path(target).name == "MEMORY.md":
            raise OSError(errno.ENOSPC, "No space left on device")
        replace(source, target)

    with monkeypatch.context() as disk:
        disk.setattr(os, "replace", full)
        failed = rpc.call("memory.forget", {"text": LISBON})
    again = rpc.call("memory.forget", {"text": LISBON})

    assert "MEMORY.md" in failed["still_in"]
    assert again["still_in"] == []
    assert _stores_holding(isolated_home, "Lisbon") == []


def test_a_chat_whose_instructions_still_hold_the_line_is_named_until_a_forget_finishes(
    fake_openai: FakeOpenAI, rpc: Rpc, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    _chat(fake_openai, rpc, rpc.call("session.create")["session_id"], "Hi")
    replace = os.replace

    def full(source: str, target: str) -> None:
        if Path(target).name == "MEMORY.md":
            raise OSError(errno.ENOSPC, "No space left on device")
        replace(source, target)

    with monkeypatch.context() as disk:
        disk.setattr(os, "replace", full)
        failed = rpc.call("memory.forget", {"text": LISBON})
    again = rpc.call("memory.forget", {"text": LISBON})

    assert {"MEMORY.md", "open chats"} <= set(failed["still_in"])
    assert again["still_in"] == []


def test_forgetting_again_takes_an_earlier_wording_a_store_still_held(
    rpc: Rpc, isolated_home: Path
) -> None:
    _lived_in(rpc, "Pune", "Mumbai")
    rpc.call("memory.forget", {"text": "Lives in Mumbai."})
    # What a store the first Forget couldn't rewrite would still hold.
    left = {
        "target": "user",
        "section": "notes",
        "text": "Lives in Pune.",
        "evidence": "",
        "at": 0,
        "moved_at": 1.0,
    }
    paths.archived_memory_file().write_text(json.dumps(left) + "\n")

    again = rpc.call("memory.forget", {"text": "Lives in Mumbai."})

    assert again["still_in"] == []
    assert _stores_holding(isolated_home, "Pune") == []


def _typed_again(rpc: Rpc) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})


def _corrected_to_it(rpc: Rpc) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": "Priya is staying put."})
    rpc.call("memory.fix_line", {"file": "business", "line": "Priya is staying put.", "to": LISBON})


def _kept_from_heard(rpc: Rpc) -> None:
    said = Said("email", "Priya moves to Lisbon in May", "m-1", None, datetime.now(UTC), "heard")
    heard.hear("memory", LISBON, None, said)
    [waiting] = rpc.call("memory.files")["learned"]["heard"]
    rpc.call("memory.keep_heard", {"key": waiting["key"]})


@pytest.mark.parametrize(
    "says_it_again",
    [_typed_again, _corrected_to_it, _kept_from_heard],
    ids=["added", "corrected to it", "kept from Heard"],
)
def test_the_users_own_line_on_a_forgotten_topic_is_kept_and_lifts_its_marker(
    says_it_again: Callable[[Rpc], None], rpc: Rpc, isolated_home: Path
) -> None:
    rpc.call("memory.add_line", {"file": "business", "text": LISBON})
    rpc.call("memory.forget", {"text": LISBON})

    says_it_again(rpc)

    assert entries_on_disk(isolated_home, "MEMORY.md") == [LISBON]
    assert rpc.call("memory.markers")["markers"] == []
