"""Forgetting a handle: it goes however it is written, someone Left out by it stays Left out
however the user wrote it, and forgetting it again changes nothing more."""

import datetime
import sqlite3
import subprocess

from atlas import paths
from atlas.store import rolodex_forgotten
from atlas.store.rolodex_forget import forget
from atlas.store.rolodex_forgotten import only_left_out
from atlas.store.rolodex_pages import Change, listed, read, write
from atlas.store.rolodex_people import left_out_of

TODAY = datetime.date(2026, 10, 23)

LEFT_OUT = "left_out: {by: them, source: sms, why: replied STOP}\n"


def _person(handles: str, body: str = "", extra: str = "") -> str:
    return (
        f"---\nkind: person\nname: Tom Reed\nhandles: [{handles}]\n{extra}updated: 2026-10-23\n"
        f"---\n\n# Tom Reed\n{body}\nUncertainties: none.\n"
    )


def _everything_in_git() -> str:
    return subprocess.run(
        ["git", "-C", str(paths.rolodex_dir()), "log", "--all", "-p", "--format=%B"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_a_phone_goes_however_it_is_written() -> None:
    tom = _person('"+1 (415) 555-0123", tom@northwind.com', "\n- Mobile +1 (415) 555-0123.\n")
    write([Change("people/tom-reed.md", tom)], by="atlas", why="reading")

    forget(lines=["+1 415 555 0123"], pages=[], why="the user asked", today=TODAY)

    page = read("people/tom-reed.md")
    assert page is not None and page.top is not None
    assert page.top.handles == ("tom@northwind.com",)
    assert "Mobile" not in page.text
    assert "555-0123" not in _everything_in_git()


def test_someone_left_out_by_a_phone_stays_left_out_when_it_is_forgotten_as_written() -> None:
    write(
        [Change("people/tom-reed.md", _person('"+1 (415) 555-0123"', extra=LEFT_OUT))],
        by="atlas",
        why="r",
    )

    assert forget(lines=["+1 (415) 555-0123"], pages=[], why="the user asked", today=TODAY) == 1

    assert left_out_of(["+14155550123"])["+14155550123"].by == "them"


def test_forgetting_the_same_left_out_address_again_changes_nothing_more() -> None:
    tom = _person("tom@northwind.com", extra=LEFT_OUT)
    write([Change("people/tom-reed.md", tom)], by="atlas", why="reading")
    forget(lines=["tom@northwind.com"], pages=[], why="the user asked", today=TODAY)
    after_one = sorted((page.path, page.name) for page in listed())

    for _ in range(2):
        forget(lines=["tom@northwind.com"], pages=[], why="the user asked", today=TODAY)

    assert sorted((page.path, page.name) for page in listed()) == after_one
    (record,) = [page for page in listed() if page.path != "people/tom-reed.md"]
    kept = read(record.path)
    assert kept is not None and kept.top is not None
    assert only_left_out(kept.top, kept.text)
    assert left_out_of(["tom@northwind.com"])["tom@northwind.com"].by == "them"


def test_marking_the_same_forget_again_keeps_one_mark(database: sqlite3.Connection) -> None:
    for _ in range(3):
        rolodex_forgotten.mark(
            database, [rolodex_forgotten.of_handle("Tom@Northwind.com")], now=1.0
        )

    assert database.execute("SELECT count(*) FROM rolodex_forgotten").fetchone() == (1,)
