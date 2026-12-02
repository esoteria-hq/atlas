"""What UpdateRolodex's forget keeps beside the folder: a mark of each page, handle and line it
forgets, so no write brings them back, and none of the Rolodex notes about them, which the next
reading would otherwise be handed (docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md);
and what it takes, said before (`takes`, on its card) and after (`went`, in its answer), so the
user is told which lines of which pages go
(docs/adr/2026-11-16-a-forget-of-lines-goes-at-once-only-in-the-users-words.md)."""

import json
import sqlite3
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import cast

import yaml

from atlas.store import rolodex_forgotten, rolodex_notes, suggestion_events
from atlas.store import rolodex_pages as pages
from atlas.store.rolodex_forget import exported_files
from atlas.store.rolodex_forgotten import Forgotten, whole_words
from atlas.store.rolodex_pages import RULES
from atlas.store.rolodex_top_block import is_handle, is_page_path, split_page, top_fields


def marks_of(lines: Sequence[str], paths: Sequence[str]) -> tuple[list[Forgotten], list[Forgotten]]:
    """The marks of the people and companies (their pages, a handle forgotten alone) and of the
    lines a forget takes, read before it, while the pages still say whom they name."""
    people = [
        person
        for path in paths
        if (page := pages.read(path)) and (person := rolodex_forgotten.of_page(page.text, path))
    ]
    people += [rolodex_forgotten.of_handle(line) for line in lines if is_handle(line)]
    words = [rolodex_forgotten.of_words(line) for line in lines if not is_handle(line)]
    return people, words


def keep_out(
    database: sqlite3.Connection, marks: Sequence[Forgotten], paths: Sequence[str], *, now: float
) -> None:
    """After the forget: keep `marks`, and forget every Rolodex note and every suggestion shown
    or picked about a page at `paths` or naming anything the user said to forget, as memory's
    entries are checked (`rolodex_forgotten.named_in`, a kept page's name aside), with the
    starters and page suggestions kept (`suggestion_events.forget_holding`). A suggestion naming
    a forgotten person by their first name alone goes too ("List roadmap questions for Victor"),
    even when it meant someone else of that name: a suggestion is a hint, written again on its
    next read."""
    rolodex_forgotten.mark(database, marks, now=now)
    gone = {path.removesuffix(".md") for path in paths}
    kept = [page.name for page in pages.listed()]
    named = rolodex_forgotten.naming(database, kept)
    first_names = [
        whole_words(name.split()[0])
        for mark in marks
        if mark.kind == "person"
        for name in mark.names
        if name.split()
    ]

    def forgotten(text: str) -> bool:
        return text.strip().removesuffix(".md") in gone or bool(named(text))

    def suggested(text: str) -> bool:
        return forgotten(text) or any(first.search(text) for first in first_names)

    rolodex_notes.forget_holding(database, forgotten)
    suggestion_events.forget_holding(database, suggested)


# The most lines a forget's card or answer names; the rest are counted.
_MOST_SAID = 10


def files() -> dict[str, str]:
    """The folder's files as they stand, by path: what a forget is read against."""
    return dict(exported_files())


def takes(lines: Sequence[str]) -> str:
    """What a forget of `lines` would take, as its card says it: each line of a page holding one
    of them, by the page's name, and how many source notes hold them. RULES.md aside, whose
    shipped lines no forget takes."""
    patterns = [whole_words(line) for line in lines if line.strip()]
    found = files()
    taken = {
        path: [line for line in text.splitlines() if any(p.search(line) for p in patterns)]
        for path, text in found.items()
        if not path.startswith("raw/") and path != RULES
    }
    notes = sum(
        1
        for path, text in found.items()
        if path.startswith("raw/") and any(p.search(text) for p in patterns)
    )
    return _listed(taken, notes) or "No line holds them now."


def went(before: Mapping[str, str], after: Mapping[str, str]) -> str:
    """What a forget took, from the folder's files `before` it and `after`: the lines of each
    page it took, by the page's name, the pages it deleted, and how many source notes it took
    from or deleted."""
    notes = sum(
        1 for path, text in before.items() if path.startswith("raw/") and after.get(path) != text
    )
    taken = {
        path: _taken_from(path, text, after[path])
        for path, text in before.items()
        if path in after and not path.startswith("raw/")
    }
    gone = [_name(path) for path in before if path not in after and not path.startswith("raw/")]
    listed = _listed(taken, notes)
    said = f"Took {listed}." if listed else ""
    if gone:
        said = f"Deleted {', '.join(gone)}." + (f" {said}" if said else "")
    return said


def _taken_from(path: str, before: str, after: str) -> list[str]:
    """The lines a forget took from the file at `path`: each line of its words that went, and of
    a page's top block, which a forget writes again whole, each field it took or took from
    (`title: Tom Reed's deputy`), never a field it only wrote again in another form."""
    raw, words = split_page(before) if is_page_path(path) else (None, before)
    raw_after, words_after = split_page(after) if is_page_path(path) else (None, after)
    taken = list((Counter(words.splitlines()) - Counter(words_after.splitlines())).elements())
    if raw == raw_after:
        return taken
    try:
        was, now = top_fields(raw or ""), top_fields(raw_after or "")
    except yaml.YAMLError:
        was = now = None
    if not isinstance(was, dict) or not isinstance(now, dict):
        lines = Counter((raw or "").splitlines()) - Counter((raw_after or "").splitlines())
        return [*lines.elements(), *taken]
    fields: list[str] = []
    for key, value in cast("dict[str, object]", was).items():
        left = cast("dict[str, object]", now).get(key)
        if left == value:
            continue
        gone: list[object] = [value]
        if isinstance(value, list) and isinstance(left, list):
            kept = cast("list[object]", left)
            gone = [item for item in cast("list[object]", value) if item not in kept]
        fields += [f"{key}: {_said(item)}" for item in gone]
    return [*fields, *taken]


def _said(value: object) -> str:
    """A top block's value as one line of words."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def _listed(taken: Mapping[str, list[str]], notes: int) -> str:
    """Each line, by its page's name, and how many source notes: what a forget's card lists as
    it waits and its answer says it took."""
    lines = [
        f"{_name(path)}: “{line.strip()}”"
        for path, each in taken.items()
        for line in each
        if line.strip()
    ]
    said = "; ".join(lines[:_MOST_SAID])
    if len(lines) > _MOST_SAID:
        said += f"; and {len(lines) - _MOST_SAID} more lines"
    if notes:
        said += f"{'; and ' if said else ''}what {notes} source note{'s' if notes > 1 else ''} held"
    return said


def _name(path: str) -> str:
    """A page by its name, as the user knows it, and the index as theirs; any other file by its
    path."""
    if path == pages.INDEX:
        return "your Rolodex's index"
    page = (
        pages.indexed(path)
        if path.endswith(".md") and "/" in path and not path.startswith("raw/")
        else None
    )
    return page.name if page else path
