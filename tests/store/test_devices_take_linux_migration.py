"""A profile upgrading to 202612031800_devices_take_linux.sql keeps every computer it knew, with
what hangs off each (a Device's watched sources), and then takes a Linux computer, which the
table refused before."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import devices
from atlas.store.db import MIGRATIONS, migrate, open_database

CHANGE = "202612031800_devices_take_linux.sql"


@pytest.mark.no_database
def test_the_computers_known_are_kept_and_a_linux_one_is_taken(tmp_path: Path) -> None:
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name != CHANGE:
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        devices.seen(database, "mac-1", name="Studio", platform="macos", connectors=[], now=1)
        database.execute("UPDATE devices SET timezone='Asia/Kolkata', mac_route=1")
        database.execute(
            "INSERT INTO device_source_watches"
            " (id,device_id,connector,resource,enabled,revision,scope_key,next_at)"
            " VALUES ('w-1','mac-1','mac_files','desktop',1,1,'k',0)"
        )
        database.commit()
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            devices.seen(database, "pc-1", name="PC", platform="linux", connectors=[], now=2)

        assert migrate(database) == [CHANGE]

        devices.seen(database, "linux-1", name="Framework", platform="linux", connectors=[], now=3)
        assert database.execute(
            "SELECT id, platform, timezone, mac_route FROM devices ORDER BY id"
        ).fetchall() == [("linux-1", "linux", None, 0), ("mac-1", "macos", "Asia/Kolkata", 1)]
        assert database.execute("SELECT device_id FROM device_source_watches").fetchall() == [
            ("mac-1",)
        ]
