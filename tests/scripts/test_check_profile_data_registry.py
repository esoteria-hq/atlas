"""`scripts/check_profile_data_registry.py`: fails on any unregistered SQLite table or
`memories/*` artifact and passes on the real repository."""

import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import check_profile_data_registry

from atlas.store.db import migrate

REPO = Path(__file__).resolve().parents[2]


def test_real_repo_passes_check_profile_data_registry() -> None:
    assert check_profile_data_registry.problems() == []
    assert check_profile_data_registry.main() == 0


def test_unregistered_table_fails_script_problems() -> None:
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        migrate(db)
        db.execute("CREATE TABLE surprise_table (id TEXT PRIMARY KEY)")

        found = check_profile_data_registry.problems(database=db)

    assert any("surprise_table" in item for item in found), found


def test_unregistered_memory_file_fails_script_problems(tmp_path: Path) -> None:
    target = tmp_path / "atlas" / "surprise_memory.py"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        'def surprise_file():\n    return atlas_home() / "memories" / "SURPRISE.md"\n',
        encoding="utf-8",
    )

    found = check_profile_data_registry.problems(root=tmp_path)

    assert any("memories/SURPRISE.md" in item for item in found), found


def test_cli_entrypoint_exits_zero() -> None:
    done = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "check_profile_data_registry.py")],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stdout + done.stderr
