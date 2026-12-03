"""Forgetting in the Rolodex: what the user forgets goes from the pages and from every commit, so
History holds no copy; Forget everything deletes the folder; Export gives it whole. Someone Left
out stays Left out by their addresses alone, whatever is forgotten."""

import os
import subprocess
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

from atlas import paths
from atlas.store.rolodex_forget import exported_files, forget, forget_everything
from atlas.store.rolodex_forgotten import only_left_out
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, listed, page_for_handle, read, write
from atlas.store.rolodex_people import LeftOut, left_out_pages

TOM = """---
kind: person
name: Tom Reed
handles: [tom@northwind.com]
updated: 2026-10-23
---

# Tom Reed

- 3 Oct: told the user he is leaving Northwind ([note](../raw/2026/10/gm-7.md))
- 9 Oct: asked for the pilot's price

Uncertainties: none.
"""
NOTE = '---\n---\nFrom tom@northwind.com, 3 Oct: "I\'m leaving Northwind in December."\n'


def _everything_in_git() -> str:
    folder = paths.rolodex_dir()
    return subprocess.run(
        ["git", "-C", str(folder), "log", "--all", "-p", "--format=%B"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_a_forgotten_line_is_in_no_file_and_no_commit() -> None:
    write([Change("people/tom-reed.md", TOM)], by="atlas", why="reading")
    page = read("people/tom-reed.md")
    assert page is not None
    write(
        [Change("people/tom-reed.md", TOM.replace("price", "price again"), page.version)],
        by="atlas",
        why="reading",
    )

    forget(lines=["told the user he is leaving Northwind"], pages=[], why="the user asked")

    page = read("people/tom-reed.md")
    assert page is not None
    assert "leaving" not in page.text
    assert "asked for the pilot's price again" in page.text
    assert "leaving Northwind" not in _everything_in_git()
    assert history()[0].why == "Forgot what the user asked: the user asked"


def test_forgetting_a_page_takes_it_and_its_source_notes_out_of_every_commit() -> None:
    write(
        [Change("people/tom-reed.md", TOM), Change("raw/2026/10/gm-7.md", NOTE)],
        by="atlas",
        why="reading",
    )

    forget(lines=["tom@northwind.com", "Tom Reed"], pages=["people/tom-reed.md"], why="forget Tom")

    assert read("people/tom-reed.md") is None
    assert read("raw/2026/10/gm-7.md") is None
    everything = _everything_in_git()
    assert "Tom Reed" not in everything and "tom@northwind.com" not in everything


def test_export_is_the_folders_files_and_forget_everything_deletes_it() -> None:
    write([Change("people/tom-reed.md", TOM)], by="atlas", why="reading")

    exported = dict(exported_files())

    assert exported["people/tom-reed.md"] == TOM
    assert {"RULES.md", "index.md", "log.md"} <= set(exported)
    assert not any(".git" in path for path in exported)

    assert forget_everything() == 0

    assert not paths.rolodex_dir().exists()
    assert not paths.rolodex_index().exists()


@contextmanager
def _undeletable(file: Path) -> Generator[None]:
    if sys.platform == "win32":
        with file.open("rb"):  # Windows won't delete a file a program holds open
            yield
        return
    file.parent.chmod(0o500)
    try:
        yield
    finally:
        file.parent.chmod(0o700)


@pytest.mark.skipif(sys.platform != "win32" and os.geteuid() == 0, reason="root deletes anyway")
def test_forget_everything_says_so_when_a_file_holding_forgotten_text_cant_be_deleted() -> None:
    write([Change("people/tom-reed.md", TOM)], by="atlas", why="reading")
    page = paths.rolodex_dir() / "people" / "tom-reed.md"

    with _undeletable(page), pytest.raises(PermissionError):
        forget_everything()


def test_forgetting_a_page_alone_takes_its_name_handles_and_notes_from_everywhere() -> None:
    tom = TOM.replace("([note](../raw/2026/10/gm-7.md))", "([note](../raw/2026/10/gm-7.md))")
    acme = (
        "---\nkind: company\nname: Acme\ndomains: [acme.com]\n"
        "deals:\n  - {name: Pilot, stage: meeting, people: [people/tom-reed]}\n"
        "updated: 2026-10-23\n---\n\n# Acme\n\n- Tom Reed runs the pilot.\n- Founded 2010.\n"
        "\nUncertainties: none.\n"
    )
    write(
        [
            Change("people/tom-reed.md", tom),
            Change("raw/2026/10/gm-7.md", NOTE),
            Change("companies/acme.md", acme),
        ],
        by="atlas",
        why="reading about Tom Reed",
    )

    forget(lines=[], pages=["people/tom-reed.md"], why="the user asked")

    everything = _everything_in_git()
    assert "Tom Reed" not in everything and "tom@northwind.com" not in everything
    assert "people/tom-reed" not in everything
    assert read("raw/2026/10/gm-7.md") is None
    company = read("companies/acme.md")
    assert company is not None and company.top is not None  # still a valid page
    assert "Founded 2010." in company.text
    assert listed("company")[0].path == "companies/acme.md"


def test_forgetting_matches_whole_words_only() -> None:
    al = "---\nkind: person\nname: Al\nupdated: 2026-10-23\n---\n\n# Al\n\nUncertainties: none.\n"
    acme = (
        "---\nkind: company\nname: Acme\nupdated: 2026-10-23\n---\n\n"
        "- The deal closed after a call.\n- Al signed.\n\nUncertainties: none.\n"
    )
    write([Change("people/al.md", al), Change("companies/acme.md", acme)], by="atlas", why="r")

    forget(lines=[], pages=["people/al.md"], why="the user asked")

    company = read("companies/acme.md")
    assert company is not None
    assert "The deal closed after a call." in company.text
    assert "Al signed." not in company.text


def _left_out_pages() -> None:
    jane = (
        "---\nkind: person\nname: Jane Roe\nhandles: [jane@old.com, jane@new.com]\n"
        "left_out: {by: them, source: raw/2026/10/gm-9.md, why: asked to stop}\n"
        "updated: 2026-10-23\n---\n\n# Jane Roe\n\n- Runs ops at Old Co.\n\nUncertainties: none.\n"
    )
    sam = (
        "---\nkind: person\nname: Sam Lee\nhandles: [sam@x.com]\n"
        "left_out: {by: user, source: chat with Jane Roe, why: not now}\n"
        "updated: 2026-10-23\n---\n\n# Sam Lee\n\nUncertainties: none.\n"
    )
    write(
        [Change("people/jane-roe.md", jane), Change("people/sam-lee.md", sam)],
        by="user",
        why="Left out",
        users_word="leave Sam out for now",
    )


def _only_left_out(address: str) -> LeftOut:
    """Who holds `address`, whose page must be only their addresses and Left out."""
    holder = page_for_handle(address)
    assert holder is not None
    page = read(holder)
    assert page is not None and page.top is not None
    assert only_left_out(page.top, page.text), page.text
    (left,) = [who for who in left_out_pages() if who.path == holder]
    return left


def test_forgetting_someone_left_out_keeps_their_addresses_left_out_and_nothing_else() -> None:
    _left_out_pages()

    kept = forget(lines=[], pages=["people/jane-roe.md"], why="forget her")

    assert kept == 1
    left = _only_left_out("jane@old.com")
    assert (left.by, left.why) == ("them", "asked to stop")
    assert left.handles == ("jane@old.com", "jane@new.com")
    everything = _everything_in_git()
    assert "Jane Roe" not in everything and "Old Co" not in everything
    assert read("people/jane-roe.md") is None
    # Someone else Left out stays as they were.
    still = read("people/sam-lee.md")
    assert still is not None and still.top is not None and still.top.left_out == "user"


def test_forgetting_an_address_of_someone_left_out_keeps_that_address_left_out() -> None:
    _left_out_pages()

    kept = forget(lines=["jane@old.com"], pages=[], why="forget her old address")

    assert kept == 1
    assert _only_left_out("jane@old.com").handles == ("jane@old.com",)
    jane = read("people/jane-roe.md")
    assert jane is not None and jane.top is not None
    assert (jane.top.handles, jane.top.left_out) == (("jane@new.com",), "them")
    # A name forgotten alone leaves the page Left out by its addresses.
    assert forget(lines=["Jane Roe"], pages=[], why="forget the name") == 0
    assert page_for_handle("jane@new.com") == "people/jane-roe.md"


def test_forget_everything_keeps_only_who_is_left_out_by_their_addresses() -> None:
    _left_out_pages()
    write([Change("people/tom-reed.md", TOM)], by="atlas", why="reading")

    assert forget_everything() == 2

    assert [page.path for page in listed()] == ["people/jane-old-com.md", "people/sam-x-com.md"]
    assert _only_left_out("jane@new.com").handles == ("jane@old.com", "jane@new.com")
    assert _only_left_out("sam@x.com").by == "user"
    everything = _everything_in_git()
    assert "Tom Reed" not in everything and "Jane Roe" not in everything
