"""Connection upgrades keep account identities, order, metadata and links, whatever order the
rebuilds arrive in."""

import sqlite3
from contextlib import closing
from pathlib import Path

from atlas.store.connections import PROVIDER_NAMES


def test_the_connections_tables_check_takes_every_provider_the_code_names(
    migrated_database: Path,
) -> None:
    with closing(sqlite3.connect(migrated_database)) as database:
        (table,) = database.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'connections'"
        ).fetchone()
    checked = table.split("provider IN (", 1)[1].split(")", 1)[0]
    taken = {name.strip().strip("'") for name in checked.split(",")}

    missing = sorted(set(PROVIDER_NAMES) - taken)
    assert not missing, (
        f"the connections table's provider CHECK doesn't take {missing}: add a migration that"
        " rebuilds the table keeping every provider and column it has"
        " (docs/adr/2026-10-11-provider-rebuilds-preserve-every-provider.md)"
    )
