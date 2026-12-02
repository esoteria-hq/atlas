"""Both provider arrival orders preserve every connection column and provider identities."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store.db import MIGRATIONS, migrate, open_database

LINEAR = "202610120001_connections_take_linear.sql"
FIGMA = "202610120002_connections_take_figma.sql"


@pytest.mark.no_database
@pytest.mark.parametrize("first", [LINEAR, FIGMA])
def test_provider_arrival_order_preserves_metadata_and_accepts_both(
    tmp_path: Path, first: str
) -> None:
    before, arrival = tmp_path / "before", tmp_path / "arrival"
    before.mkdir()
    arrival.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < LINEAR:
            shutil.copy(migration, before)
    shutil.copy(MIGRATIONS / first, arrival)
    with closing(open_database()) as database:
        migrate(database, before)
        providers = (
            "google",
            "microsoft",
            "slack",
            "notion",
            "hubspot",
            "salesforce",
            "pipedrive",
            "github",
            "apollo",
            "instantly",
            "clay",
        )
        for index, provider in enumerate(providers):
            database.execute(
                "INSERT INTO connections VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    provider,
                    provider,
                    "rep@test.com",
                    provider + ":member",
                    "Rep",
                    "read write",
                    "needs_reconnect",
                    "Reconnect",
                    index,
                    "workspace",
                    "Acme",
                    "acme",
                    "crm",
                    "CRM",
                    "https://crm.test",
                    "member",
                    '{"setting":"kept"}',
                    "Notice",
                ),
            )
        database.commit()
        expected = database.execute("SELECT rowid,* FROM connections ORDER BY rowid").fetchall()
        migrate(database, arrival)
        assert (
            database.execute("SELECT rowid,* FROM connections ORDER BY rowid").fetchall()
            == expected
        )
        for provider in ("linear", "figma"):
            database.execute(
                "INSERT INTO connections(id,provider,address,account_key,connected_at) "
                "VALUES (?,?,?,?,?)",
                (provider, provider, "rep@test.com", provider, 20),
            )
        database.commit()
        migrate(database)
        # Later migrations may add columns (who connected it, through an admin link): the ones
        # there before are kept as they were.
        after = database.execute("SELECT rowid,* FROM connections ORDER BY rowid").fetchall()
        assert [row[: len(expected[0])] for row in after[:11]] == expected
        assert database.execute("PRAGMA foreign_key_check").fetchall() == []
