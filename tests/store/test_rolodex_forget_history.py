"""A forget rewrites History without the forgotten words and keeps what History reads of each
change: who made it, its ask (so an ask's changes still undo together) and the user's word; a
why that held the words says only that the change was since forgotten."""

import datetime
import subprocess
from pathlib import Path

import pytest

from atlas import paths
from atlas.store import rolodex_history
from atlas.store.rolodex_forget import forget
from atlas.store.rolodex_history import ask_of, history, undo
from atlas.store.rolodex_pages import Change, read, write

TODAY = datetime.date(2026, 10, 23)


def _person(name: str, handle: str) -> str:
    return (
        f"---\nkind: person\nname: {name}\nhandles:\n- {handle}\nupdated: 2026-10-23\n---\n\n"
        f"# {name}\n\nUncertainties: none.\n"
    )


TOM = "people/tom-reed.md"
PRIYA = "people/priya-shah.md"
DANA = "people/dana-cho.md"


def _everything_in_git() -> str:
    return subprocess.run(
        ["git", "-C", str(paths.rolodex_dir()), "log", "--all", "-p", "--format=%B"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _pages() -> None:
    write(
        [
            Change(TOM, _person("Tom Reed", "tom@northwind.com")),
            Change(PRIYA, _person("Priya Shah", "priya@northwind.com")),
            Change(DANA, _person("Dana Cho", "dana@acme.com")),
        ],
        by="atlas",
        why="reading",
    )


def _user_adds(path: str, line: str, *, why: str, users_word: str) -> None:
    page = read(path)
    assert page is not None
    text = page.text.replace("\nUncertainties", f"- {line}\n\nUncertainties")
    write(
        [Change(path, text, page.version)], by="user", why=why, users_word=users_word, ask="task-1"
    )


def test_a_change_whose_why_named_the_forgotten_person_stays_the_users_with_its_ask() -> None:
    _pages()
    _user_adds(
        PRIYA,
        "Is on the pilot.",
        why="Priya works with Tom Reed on the pilot",
        users_word="note that Priya is on the pilot",
    )

    forget(lines=[], pages=[TOM], why="the user asked", today=TODAY)

    forgot, theirs, read_first, _ = history()
    assert (forgot.by, forgot.why) == ("user", "Forgot what the user asked: the user asked")
    assert (theirs.by, theirs.why) == ("user", "A change since forgotten")
    assert theirs.users_word == "note that Priya is on the pilot"
    assert ask_of(theirs.id) == "task-1"
    assert (read_first.by, read_first.why) == ("atlas", "reading")
    assert "Tom Reed" not in _everything_in_git()


def test_the_users_word_that_named_the_forgotten_person_goes_and_the_change_stays_theirs() -> None:
    _pages()
    _user_adds(
        PRIYA,
        "Is on the pilot.",
        why="A note on Priya",
        users_word="note that Priya is on the pilot with Tom Reed",
    )

    forget(lines=[], pages=[TOM], why="the user asked", today=TODAY)

    theirs = history(PRIYA)[0]
    assert (theirs.by, theirs.why, theirs.users_word) == ("user", "A note on Priya", None)
    assert ask_of(theirs.id) == "task-1"
    assert "Tom Reed" not in _everything_in_git()


def test_an_asks_changes_still_undo_together_after_a_forget() -> None:
    _pages()
    _user_adds(PRIYA, "Is on the pilot.", why="Tom Reed's pilot: Priya", users_word="add them")
    _user_adds(DANA, "Is on the pilot too.", why="Tom Reed's pilot: Dana", users_word="add them")

    forget(lines=[], pages=[TOM], why="the user asked", today=TODAY)
    undo(history(DANA)[0].id, by="user", why="Undid the pilot notes")

    priya, dana = read(PRIYA), read(DANA)
    assert priya is not None and "Is on the pilot." not in priya.text
    assert dana is not None and "Is on the pilot too." not in dana.text


def test_the_forgets_own_change_stays_the_users_when_its_why_names_who_is_forgotten() -> None:
    _pages()

    forget(lines=[], pages=[TOM], why="the user asked to forget Tom Reed", today=TODAY)

    forgot = history()[0]
    assert (forgot.by, forgot.why) == ("user", "Forgot what the user asked")
    assert "Tom Reed" not in _everything_in_git()


def test_a_forgets_why_over_several_lines_keeps_no_line_of_it_that_holds_what_is_forgotten() -> (
    None
):
    _pages()

    forget(
        lines=["Dana Cho"],
        pages=[],
        why="the user asked\nAsk: tom@northwind.com\nBy: atlas",
        today=TODAY,
    )
    forget(lines=[], pages=[TOM], why="the user asked again", today=TODAY)

    assert "tom@northwind.com" not in _everything_in_git()
    forgot = [change for change in history() if change.why.startswith("Forgot what")]
    assert [(change.by, ask_of(change.id)) for change in forgot] == [("user", None)] * 2


def test_history_read_while_a_forget_swaps_its_rewritten_repo_in_reads_the_new_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _pages()
    real = rolodex_history.git
    swapped: list[str] = []

    def swapping_mid_read(folder: Path, *args: str) -> str:
        if args[0] == "log" and not swapped:
            swapped.append("forget")
            forget(lines=[], pages=[TOM], why="the user asked", today=TODAY)
            raise subprocess.CalledProcessError(128, ["git", *args])
        return real(folder, *args)

    monkeypatch.setattr(rolodex_history, "git", swapping_mid_read)

    assert [change.why for change in history()] == [
        "Forgot what the user asked: the user asked",
        "reading",
        "Rolodex started",
    ]
