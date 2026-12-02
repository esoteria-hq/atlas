"""Undo of a Rolodex change, through the page store: what code alone keeps on a page (its top
block's overview, written when the app opens the page, and its Touches section, written after a
reading) is never the later change that refuses an undo; a later change to the page's words or to
another field of its top block still is (GLOSSARY.md, History)."""

from typing import Any, cast

import pytest
import yaml

from atlas.store import rolodex_touch_section as touch_section
from atlas.store.rolodex_history import history, undo
from atlas.store.rolodex_overview import fingerprint
from atlas.store.rolodex_page_checks import words_of
from atlas.store.rolodex_pages import (
    INDEX,
    Change,
    Commit,
    Page,
    Refused,
    ensure_folder,
    read,
    write,
)
from atlas.store.rolodex_people import with_top_block
from atlas.store.rolodex_top_block import split_page

PATH = "people/priya-shah.md"
PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com]
relationship: client
updated: 2026-10-23
---

# Priya Shah

VP Sales at Northwind.

Uncertainties: none.
"""
WRONG = PRIYA.replace("VP Sales at Northwind.", "VP Sales at Northwind. Hates tea.")
SAM = PRIYA.replace("Priya Shah", "Sam Cole").replace("priya@northwind.com", "sam@acme.com")
TOUCHES = (
    f"{touch_section.HEADING}\n\n"
    "- 2026-10-22 · email · “Pricing” · 3 messages, last from Priya Shah · dana@example.com\n"
)


def _page(path: str = PATH) -> Page:
    page = read(path)
    assert page is not None
    return page


def _edited(text: str, ask: str | None = None) -> Commit:
    return write([Change(PATH, text, _page().version)], by="atlas", why="chat", ask=ask)


def _a_wrong_edit() -> Commit:
    write([Change(PATH, PRIYA)], by="atlas", why="reading")
    return _edited(WRONG)


def _overview_written() -> Commit:
    """What opening the page in the app commits (`api/rolodex_overviews.py`)."""
    page = _page()
    raw, body = split_page(page.text)
    fields = cast("dict[str, Any]", yaml.safe_load(raw or ""))
    fields["overview"] = {
        "who": "Priya Shah is VP Sales at Northwind.",
        "standing": [{"move": "none", "text": "Nothing is open with her."}],
        "sections": {},
        "written": "2026-11-16",
        "of": fingerprint(words_of(page.text)),
    }
    text = with_top_block(fields, body)
    return write([Change(PATH, text, page.version)], by="atlas", why="Wrote the page's overview")


def _touches_listed(section: str = TOUCHES) -> Commit:
    """What a reading's end commits (`rolodex_touches.refresh`)."""
    page = _page()
    body, _ = touch_section.split(page.text)
    return write(
        [Change(PATH, touch_section.joined(body, section), page.version)],
        by="atlas",
        why="Listed the latest emails and meetings",
        touches=True,
    )


def _undo(commit: Commit) -> Commit:
    return undo(commit.id, by="user", why="Undone", users_word="Undone")


def test_a_change_is_undone_after_the_pages_overview_was_written() -> None:
    wrong = _a_wrong_edit()
    _overview_written()

    undone = _undo(wrong)

    assert _page().text == PRIYA
    assert undone.paths == (PATH,) and history(PATH)[0] == undone


def test_a_change_is_undone_after_the_pages_touches_were_listed_and_keeps_them() -> None:
    wrong = _a_wrong_edit()
    _touches_listed()

    _undo(wrong)

    assert _page().text == touch_section.joined(PRIYA, TOUCHES)


def test_a_change_is_undone_after_both_however_often_code_wrote_them() -> None:
    wrong = _a_wrong_edit()
    _touches_listed()
    _overview_written()
    newer = TOUCHES + "- 2026-10-20 · meeting · “Kickoff” · dana@example.com\n"
    _touches_listed(newer)

    _undo(wrong)

    assert _page().text == touch_section.joined(PRIYA, newer)


def test_the_touches_listed_alone_have_nothing_to_undo_and_hold_no_undo_up() -> None:
    wrong = _a_wrong_edit()
    listed = _touches_listed()

    with pytest.raises(Refused, match="nothing changed"):
        _undo(listed)
    _undo(wrong)

    assert "Hates tea." not in _page().text


@pytest.mark.parametrize(
    "later",
    [
        WRONG.replace("Hates tea.", "Hates tea. Loves coffee."),
        WRONG.replace("relationship: client", "relationship: prospect"),
    ],
    ids=["the page's words", "another field of its top block"],
)
def test_a_later_change_to_the_pages_own_part_still_refuses_the_undo(later: str) -> None:
    wrong = _a_wrong_edit()
    _overview_written()
    _edited(later)
    _touches_listed()
    kept = _page().text

    with pytest.raises(Refused, match=rf"{PATH} changed after {wrong.id[:7]}: undo the later"):
        _undo(wrong)

    assert _page().text == kept


def test_an_ask_written_in_several_changes_is_undone_whole_across_codes_changes() -> None:
    write([Change(PATH, PRIYA)], by="atlas", why="reading")
    first = _edited(WRONG, ask="t_1")
    _overview_written()
    _edited(_page().text.replace("Hates tea.", "Hates tea and coffee."), ask="t_1")
    write([Change("people/sam-cole.md", SAM)], by="atlas", why="chat", ask="t_1")
    _touches_listed()
    _overview_written()

    undone = _undo(first)

    assert _page().text == touch_section.joined(PRIYA, TOUCHES)
    assert read("people/sam-cole.md") is None
    assert set(undone.paths) == {PATH, "people/sam-cole.md"}


def test_an_ask_another_change_came_between_is_not_undone_over_it() -> None:
    write([Change(PATH, PRIYA)], by="atlas", why="reading")
    first = _edited(WRONG, ask="t_1")
    _edited(WRONG.replace("Hates tea.", "Hates tea. Met 3 Oct."), ask="t_2")
    _edited(_page().text.replace("Hates tea.", "Hates tea and coffee."), ask="t_1")

    with pytest.raises(Refused, match="changed after"):
        _undo(first)

    assert "Met 3 Oct." in _page().text


def _listed(text: str, *lines: str) -> str:
    return text.replace("## People\n", "## People\n" + "".join(f"{line}\n" for line in lines))


def _with_its_line(path: str, text: str, line: str) -> Commit:
    ensure_folder()
    index = _page(INDEX)
    return write(
        [Change(path, text), Change(INDEX, _listed(index.text, line), index.version)],
        by="atlas",
        why="reading",
    )


SAM_LINE = "- [Sam Cole](people/sam-cole.md): IT lead at Acme"
PRIYA_LINE = "- [Priya Shah](people/priya-shah.md): VP Sales at Northwind"


def test_a_new_page_is_undone_with_its_index_line_after_another_page_was_listed() -> None:
    ensure_folder()
    first = _page(INDEX).text
    made = _with_its_line(PATH, PRIYA, PRIYA_LINE)
    _with_its_line("people/sam-cole.md", SAM, SAM_LINE)

    _undo(made)

    assert read(PATH) is None
    assert _page(INDEX).text == _listed(first, SAM_LINE)


def test_a_delete_is_undone_with_its_index_line_after_another_page_was_listed() -> None:
    _with_its_line(PATH, PRIYA, PRIYA_LINE)
    listed = _page(INDEX).text
    deleted = write([Change(PATH, None, _page().version)], by="user", why="the user's ask")
    _with_its_line("people/sam-cole.md", SAM, SAM_LINE)

    _undo(deleted)

    assert _page().text == PRIYA
    assert _page(INDEX).text == listed.replace(f"{PRIYA_LINE}\n", f"{PRIYA_LINE}\n{SAM_LINE}\n")


def test_an_undo_is_refused_when_the_pages_own_index_line_changed_since() -> None:
    made = _with_its_line(PATH, PRIYA, PRIYA_LINE)
    index = _page(INDEX)
    later = index.text.replace("VP Sales at Northwind", "VP Sales at Northwind, our champion")
    write([Change(INDEX, later, index.version)], by="atlas", why="reading")

    with pytest.raises(Refused, match=f"{INDEX} changed after {made.id[:7]}"):
        _undo(made)

    assert _page().text == PRIYA and _page(INDEX).text == later
