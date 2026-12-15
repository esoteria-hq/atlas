"""Static check: every migrated SQLite table and every `memories/*` artifact under `atlas/` is
registered in `atlas/store/profile_data_registry.py` with its Forget everything fate and
finished-work retention policy."""

from __future__ import annotations

import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _migrated_memory_db() -> sqlite3.Connection:
    from atlas.store.db import migrate

    connection = sqlite3.connect(":memory:", isolation_level=None)
    connection.execute("PRAGMA foreign_keys = ON")
    migrate(connection)
    return connection


def problems(root: Path = ROOT, database: sqlite3.Connection | None = None) -> list[str]:
    """Return every profile data registry problem across SQLite tables and `memories/*` files."""
    from atlas.store.profile_data_registry import (
        table_retention,
        verify_memory_artifacts,
        verify_tables,
    )

    found: list[str] = []
    if database is not None:
        found.extend(verify_tables(database))
    else:
        with closing(_migrated_memory_db()) as connection:
            found.extend(verify_tables(connection))
    # Force construction of the unified typed registry view so mismatches surface here too.
    _ = table_retention()
    found.extend(verify_memory_artifacts(root))
    return found


def main() -> int:
    found = problems()
    for problem in found:
        print(problem)
    if found:
        print(
            f"check_profile_data_registry: {len(found)} problem(s). Register every table in"
            " atlas/store/forget_everything_tables.py and atlas/store/profile_data_registry.py,"
            " and every memories/* artifact in MEMORY_ARTIFACTS."
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
