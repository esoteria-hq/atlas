"""A change to the Rolodex is written whole or not at all: whatever of it can't be kept (a delete
of a file that isn't there, half of a character, a name too long for a file, a why git can't hold)
is refused in the checks, in words the model acts on, before any of its files is on disk."""

import pytest

from atlas import paths
from atlas.store import rolodex_pages
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, Refused, page_for_handle, read, write

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com]
updated: 2026-10-23
---

# Priya Shah

VP Sales at Northwind.

Uncertainties: none.
"""
BOB = PRIYA.replace("Priya Shah", "Bob Lee").replace("priya@northwind.com", "bob@x.com")
DANA = PRIYA.replace("Priya Shah", "Dana Wu").replace("priya@northwind.com", "dana@x.com")
# Half of an emoji's pair, as JSON's "\ud83d" reads.
HALF = "\ud83d"


def _kept_priya() -> str:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")
    page = read("people/priya-shah.md")
    assert page is not None
    return page.version


def _nothing_was_written() -> None:
    folder = paths.rolodex_dir()
    page = read("people/priya-shah.md")
    assert page is not None and page.text == PRIYA
    assert read("people/bob-lee.md") is None and page_for_handle("bob@x.com") is None
    assert sorted(file.name for file in (folder / "people").iterdir()) == ["priya-shah.md"]
    assert rolodex_pages.git(folder, "status", "--short") == ""
    assert [c.why for c in history()] == ["reading", "Rolodex started"]


def _edit_and_new_page_with(version: str, last: Change) -> list[Change]:
    edited = PRIYA.replace("VP Sales", "CEO")
    return [
        Change("people/priya-shah.md", edited, version),
        Change("people/bob-lee.md", BOB),
        last,
    ]


def test_a_delete_of_a_file_that_isnt_there_is_refused_before_anything_is_written() -> None:
    version = _kept_priya()

    with pytest.raises(Refused, match=r"people/ghost\.md isn't in the Rolodex.*nothing to delete"):
        write(
            _edit_and_new_page_with(version, Change("people/ghost.md", None)),
            by="atlas",
            why="merge",
        )

    _nothing_was_written()


@pytest.mark.parametrize(
    "path", ["people/dana-wu.md", "raw/2026/10/gm-1.md"], ids=["a page's words", "a source note"]
)
def test_half_a_character_in_a_files_text_is_refused_before_anything_is_written(path: str) -> None:
    version = _kept_priya()

    with pytest.raises(Refused, match=rf"{path} holds '\\ud83d', half of a character"):
        write(
            _edit_and_new_page_with(version, Change(path, DANA + f"\nSaid {HALF} thanks.\n")),
            by="atlas",
            why="reading",
        )

    _nothing_was_written()


@pytest.mark.parametrize("length", [248, 300], ids=["too long once written", "too long to name"])
def test_a_name_too_long_for_a_file_is_refused_before_anything_is_written(length: int) -> None:
    version = _kept_priya()
    long = "people/" + "a" * length + ".md"

    with pytest.raises(Refused, match="too long a name for a Rolodex file: at most 247"):
        write(_edit_and_new_page_with(version, Change(long, DANA)), by="atlas", why="reading")

    _nothing_was_written()
    with pytest.raises(Refused, match="too long a name"):
        read(long)


def test_the_longest_name_a_file_can_have_is_written() -> None:
    longest = "people/" + "a" * 247 + ".md"

    write([Change(longest, PRIYA)], by="atlas", why="reading")

    page = read(longest)
    assert page is not None and page.text == PRIYA


@pytest.mark.parametrize(
    ("why", "users_word", "ask", "refusal"),
    [
        (f"merged {HALF}", None, None, r"why holds '\\ud83d', half of a character"),
        ("merged", f"merge them {HALF}", None, "users_word holds .*half of a character"),
        ("merged \x00 them", None, None, "why holds a NUL character"),
        ("merged", None, "t_1\x00", "ask holds a NUL character"),
    ],
    ids=["half a character in why", "in users_word", "a NUL in why", "a NUL in ask"],
)
def test_words_a_change_cant_be_committed_with_are_refused_before_anything_is_written(
    why: str, users_word: str | None, ask: str | None, refusal: str
) -> None:
    version = _kept_priya()
    changes = [
        Change("people/priya-shah.md", PRIYA.replace("VP Sales", "CEO"), version),
        Change("people/bob-lee.md", BOB),
    ]

    with pytest.raises(Refused, match=refusal):
        write(changes, by="atlas", why=why, users_word=users_word, ask=ask)

    _nothing_was_written()
