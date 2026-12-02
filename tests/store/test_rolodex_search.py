"""Searching the Rolodex's pages through the page store: a page is found however the words are
typed, a name written in Chinese by any of its characters, a phone with or without its
punctuation, and a word in another form than the page has it; with no page holding every word,
the pages holding most of them come back, said to hold only some."""

import unicodedata

import pytest

from atlas.store.rolodex_pages import Change, search, write

PRIYA = """---
kind: person
name: Priya Shah
handles: [priya@northwind.com, '+1 (415) 555-0100']
updated: 2026-10-23
---

# Priya Shah

Keeps her résumé current. Her friend 李雷 runs the pilot.

Uncertainties: none.
"""


@pytest.mark.parametrize(
    "words",
    [
        unicodedata.normalize("NFD", "résumé"),
        "雷",
        "李雷",
        "4155550100",
        "+14155550100",
        "5550100",
        "(415) 555-0100",
    ],
    ids=[
        "an accent typed as its own mark",
        "the second character of a Chinese name",
        "a Chinese name whole",
        "a phone without its country code or punctuation",
        "a phone in international form",
        "a phone's local number",
        "a phone as written",
    ],
)
def test_a_page_is_found_however_its_words_are_typed(words: str) -> None:
    write([Change("people/priya-shah.md", PRIYA)], by="atlas", why="reading")

    assert [hit.page.path for hit in search(words).hits] == ["people/priya-shah.md"]


def _person(slug: str, body: str) -> Change:
    name = slug.replace("-", " ").title()
    return Change(
        f"people/{slug}.md",
        f"---\nkind: person\nname: {name}\nupdated: 2026-10-01\n---\n\n# {name}\n\n{body}"
        "\n\nUncertainties: none.\n",
    )


def test_a_word_finds_a_page_that_has_it_in_another_form() -> None:
    write(
        [_person("helena-brandt", "Wanted a short monthly update on the 1st.")],
        by="atlas",
        why="reading",
    )

    found = search("wants monthly updates")

    assert [hit.page.path for hit in found.hits] == ["people/helena-brandt.md"]
    assert found.every_word


def test_with_no_page_holding_every_word_the_pages_holding_most_come_first() -> None:
    write(
        [
            _person("celeste-arkwright", "Partner at Northbeam. Reads only one-page memos."),
            _person("marcus-oyelaran", "Partner at Quarry Lane; passed early, came back in."),
            _person("dana-whitcomb", "Procurement manager at Kessler."),
        ],
        by="atlas",
        why="reading",
    )

    found = search("investor partner who passed early then came back")

    assert not found.every_word
    assert [hit.page.path for hit in found.hits] == [
        "people/marcus-oyelaran.md",
        "people/celeste-arkwright.md",
    ]
    assert "passed early" in found.hits[0].said
