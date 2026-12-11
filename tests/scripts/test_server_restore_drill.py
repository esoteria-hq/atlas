"""The server's restore drill checks a restore itself: a restore missing a row or a file, or
holding a file the profile never had, fails it."""

import importlib
import sqlite3
import sys
from pathlib import Path
from types import ModuleType

import pytest

CONFORMANCE = Path(__file__).resolve().parents[2] / "infra/server/conformance"


@pytest.fixture
def drill(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(sys, "path", [str(CONFORMANCE), *sys.path])
    return importlib.import_module("infra.server.conformance.restore_drill")


def home(folder: Path, notes: list[str], memory: str) -> Path:
    (folder / "memories").mkdir(parents=True)
    (folder / "memories" / "USER.md").write_text(memory)
    with sqlite3.connect(folder / "atlas.db") as writing:
        writing.execute("CREATE TABLE notes (body TEXT)")
        writing.executemany("INSERT INTO notes VALUES (?)", [(note,) for note in notes])
    writing.close()
    return folder


def test_a_restore_holding_every_row_and_file_passes(drill: ModuleType, tmp_path: Path) -> None:
    source = home(tmp_path / "source", ["one", "two"], "Sam.\n")

    drill.compare(source, home(tmp_path / "restored", ["one", "two"], "Sam.\n"))


def test_a_restore_missing_a_row_fails(drill: ModuleType, tmp_path: Path) -> None:
    source = home(tmp_path / "source", ["one", "two"], "Sam.\n")

    with pytest.raises(drill.Failed, match="notes"):
        drill.compare(source, home(tmp_path / "restored", ["one"], "Sam.\n"))


def test_a_restore_with_a_changed_file_fails(drill: ModuleType, tmp_path: Path) -> None:
    source = home(tmp_path / "source", ["one"], "Sam.\n")

    with pytest.raises(drill.Failed, match="memories/USER.md"):
        drill.compare(source, home(tmp_path / "restored", ["one"], "Kim.\n"))
