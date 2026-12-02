"""What Atlas knows shows memory to the user as "you" while it stays stored about "the user", as
the model reads it (.scratch/verification-2026-11-03/spec.md, decision 7): every line carries the
words the page shows beside the stored words that name it, and an edit to a line shown as "you"
is stored about the user again."""

import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from atlas.memory import archive, heard
from atlas.memory.archive import Archived
from atlas.memory.daily import Said
from atlas.memory.layout import Line
from atlas.store import brief_notes
from atlas.store.db import connect
from tests.api.memory_calls import call_memory, entries_on_disk, text_on_disk, write_entries
from tests.api.rpc import Rpc
from tests.api.test_ws_memory_edits import point_id, refusal
from tests.fakes.fake_openai import FakeOpenAI

PREFERS = "The user prefers short emails."
MANAGER = "The user's manager is Sam."


def shown(lines: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(line["text"], line["shown"]) for line in lines]


def test_every_section_shows_its_lines_as_you_and_names_them_as_stored(
    rpc: Rpc, isolated_home: Path
) -> None:
    write_entries(
        isolated_home,
        "USER.md",
        MANAGER,
        "Lives in Pune.",
        Line("context", "The user is closing Acme."),
    )
    write_entries(
        isolated_home,
        "MEMORY.md",
        "Sam reports to the user.",
        Line("preferences", PREFERS),
        "Who buys it: the user's old clients",
    )
    stored = text_on_disk(isolated_home, "USER.md"), text_on_disk(isolated_home, "MEMORY.md")

    files = rpc.call("memory.files")
    points = rpc.call("memory.overview")["points"]

    assert shown(files["about"]["lines"]) == [
        (MANAGER, "Your manager is Sam."),
        ("Lives in Pune.", "Lives in Pune."),
    ]
    assert shown(files["context"]) == [("The user is closing Acme.", "You are closing Acme.")]
    assert shown(files["preferences"]) == [(PREFERS, "You prefer short emails.")]
    assert shown(files["business"]["lines"]) == [
        ("Sam reports to the user.", "Sam reports to you.")
    ]
    assert files["selling"] == [
        {"key": "who_buys", "value": "the user's old clients", "shown": "your old clients"}
    ]
    assert [(p["text"], p["shown"], p["raw"]) for p in points] == [
        (MANAGER, "Your manager is Sam.", None),
        ("Lives in Pune.", "Lives in Pune.", None),
        ("The user is closing Acme.", "You are closing Acme.", None),
        (PREFERS, "You prefer short emails.", None),
        ("Sam reports to the user.", "Sam reports to you.", None),
        (
            "Who buys it: the user's old clients",
            "Who buys it: your old clients",
            "your old clients",
        ),
    ]
    # The model reads the files as they were.
    assert (text_on_disk(isolated_home, "USER.md"), text_on_disk(isolated_home, "MEMORY.md")) == (
        stored
    )


def test_recently_learned_and_dropped_lines_show_as_you(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session = rpc.call("session.create")["session_id"]
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "write", "section": "Facts", "fact": "The user sells to hospitals."},
    )
    call_memory(
        fake_openai,
        rpc,
        session,
        {"action": "forget", "section": "Facts", "fact": "The user sells to hospitals."},
        {"action": "write", "section": "Facts", "fact": "The user sells to clinics."},
    )

    files = rpc.call("memory.files")

    learned = files["learned"]["lines"]
    assert shown(learned)[:2] == [
        ("The user sells to clinics.", "You sell to clinics."),
        ("The user sells to hospitals.", "You sell to hospitals."),
    ]
    [dropped] = files["business"]["dropped"]
    assert (dropped["text"], dropped["shown"], dropped["to"], dropped["to_shown"]) == (
        "The user sells to hospitals.",
        "You sell to hospitals.",
        "The user sells to clinics.",
        "You sell to clinics.",
    )


def test_heard_and_archived_lines_show_as_you(rpc: Rpc) -> None:
    said = Said(
        "email", "Dana got promoted", None, None, datetime.now(UTC), "heard", heard_from="Dana"
    )
    heard.hear("user", "The user leads the Nordics team.", "Notes", said)
    archive.keep([Archived(Line("facts", "The user's first client was Globex."), 0, time.time())])

    files = rpc.call("memory.files")

    assert shown(files["learned"]["heard"]) == [
        ("The user leads the Nordics team.", "You lead the Nordics team.")
    ]
    assert shown(files["archived"]) == [
        ("The user's first client was Globex.", "Your first client was Globex.")
    ]


def test_an_edit_to_a_line_shown_as_you_is_stored_about_the_user(
    rpc: Rpc, isolated_home: Path
) -> None:
    write_entries(isolated_home, "USER.md", MANAGER)
    write_entries(
        isolated_home,
        "MEMORY.md",
        "Sam reports to the user.",
        Line("preferences", PREFERS),
        "Who buys it: the user's old clients",
    )

    rpc.call("memory.edit", {"id": point_id("about", MANAGER), "text": "Your manager is Priya."})
    rpc.call(
        "memory.fix_line",
        {"file": "preferences", "line": PREFERS, "to": "You prefer long emails."},
    )
    rpc.call(
        "memory.fix_line",
        {"file": "business", "line": "Sam reports to the user.", "to": "Sam reports to you now."},
    )
    rpc.call("memory.save_selling", {"key": "who_buys", "value": "your old clients and CFOs"})

    assert entries_on_disk(isolated_home, "USER.md") == ["The user's manager is Priya."]
    assert entries_on_disk(isolated_home, "MEMORY.md") == [
        "Sam reports to the user now.",
        "Who buys it: the user's old clients and CFOs",
        "The user prefers long emails.",
    ]


def test_the_shown_words_saved_unchanged_correct_nothing(rpc: Rpc, isolated_home: Path) -> None:
    write_entries(isolated_home, "MEMORY.md", Line("preferences", PREFERS))

    said = refusal(
        rpc,
        "memory.fix_line",
        {"file": "preferences", "line": PREFERS, "to": "You prefer short emails."},
    )

    assert said == "oneSentence"
    assert entries_on_disk(isolated_home, "MEMORY.md") == [PREFERS]


def test_a_line_the_user_adds_or_one_never_shown_as_you_keeps_their_words(
    rpc: Rpc, isolated_home: Path
) -> None:
    """There "you" is Atlas, as in anything the user tells Atlas."""
    write_entries(isolated_home, "USER.md", "Lives in Pune.")

    rpc.call("memory.add_line", {"file": "preferences", "text": "You should cc my manager."})
    rpc.call(
        "memory.fix_line",
        {"file": "about", "line": "Lives in Pune.", "to": "You can reach me in Pune."},
    )

    assert entries_on_disk(isolated_home, "MEMORY.md") == ["You should cc my manager."]
    assert entries_on_disk(isolated_home, "USER.md") == ["You can reach me in Pune."]


def test_a_brief_note_shows_as_you_and_an_edit_is_stored_about_the_user(rpc: Rpc) -> None:
    with closing(connect()) as database:
        note = brief_notes.add(
            database, "morning", "Add the weather in the user's city.", session_id=None, now=1.0
        )

    [point] = rpc.call("memory.overview")["points"]
    rpc.call("memory.edit", {"id": point["id"], "text": "Add the weather in your home town."})

    assert (point["shown"], point["raw"]) == (
        "Morning brief: Add the weather in your city.",
        "Add the weather in your city.",
    )
    with closing(connect()) as database:
        kept = brief_notes.find(database, note.id)
    assert kept is not None
    assert kept.text == "Add the weather in the user's home town."
