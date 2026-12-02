"""A Rolodex folder a stop left half made (inside `git init`, or after it and before the first
commit) is made whole on its next use, so Forget everything and every write work on it."""

import datetime
import sqlite3
import subprocess
from collections.abc import Callable

import pytest

from atlas import paths
from atlas.store.forgetting import Forgetting
from atlas.store.rolodex_forget import FORGETTING
from atlas.store.rolodex_history import history
from atlas.store.rolodex_pages import Change, ensure_folder, first_rules, read, write


def _git_init_only() -> None:
    folder = paths.rolodex_dir()
    folder.mkdir(parents=True)
    subprocess.run(["git", "-C", str(folder), "init", "-q", "-b", "main"], check=True)


def _empty_git() -> None:
    (paths.rolodex_dir() / ".git").mkdir(parents=True)


class _NothingRunning:
    async def forget_session(self, session_id: str) -> None: ...

    async def delete_routine(self, routine_id: str) -> None: ...


@pytest.mark.parametrize("stopped", [_git_init_only, _empty_git])
def test_a_half_made_folder_is_made_whole_on_its_next_use(stopped: Callable[[], None]) -> None:
    stopped()

    ensure_folder()

    rules = read("RULES.md")
    assert rules is not None and rules.text == first_rules()
    assert read("log.md") is not None and read("index.md") is not None
    assert [change.why for change in history()] == ["Rolodex started"]
    write([Change("raw/2026/10/gm-1.md", "---\n---\nA note.\n")], by="atlas", why="reading")


@pytest.mark.parametrize("stopped", [_git_init_only, _empty_git])
def test_forget_everything_runs_on_a_half_made_folder(
    database: sqlite3.Connection, stopped: Callable[[], None]
) -> None:
    stopped()
    (step,) = FORGETTING

    for _ in range(2):  # the user's second press, after the first
        step.run(Forgetting(database, _NothingRunning(), 1.0, datetime.date(2026, 11, 16), "p"))
        assert not paths.rolodex_dir().exists()
