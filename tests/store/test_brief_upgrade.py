"""Adding built-in brief routines preserves existing routine clocks on upgraded profiles."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import db, routines


@pytest.mark.no_database
def test_brief_upgrade_preserves_explicit_routine_timezones(tmp_path: Path) -> None:
    previous = tmp_path / "previous-migrations"
    previous.mkdir()
    # The profile before briefs: without them, and without what later changes their table.
    briefs = ("keep_brief_editions", "allow_builtin_brief_routines", "write_up_actions")
    for migration in db.MIGRATIONS.glob("*.sql"):
        if migration.name < "202610130000" and not any(name in migration.name for name in briefs):
            shutil.copy(migration, previous / migration.name)
    shutil.copy(db.MIGRATIONS / "batches.json", previous / "batches.json")
    with closing(db.open_database()) as connection:
        db.migrate(connection, previous)
        connection.execute(
            "INSERT INTO routines(id,name,instruction,schedule,timezone,enabled,next_at,"
            "created_at,follows_rep) VALUES(?,?,?,?,?,1,?,?,0)",
            (
                "new-york",
                "New York preparation",
                "Prepare the account review.",
                "0 9 * * *",
                "America/New_York",
                1791637200,
                1791558000,
            ),
        )
        connection.commit()
        db.migrate(connection)
        upgraded = routines.find(connection, "new-york")
        assert upgraded is not None
        assert upgraded.timezone == "America/New_York"
        assert not upgraded.follows_rep
        built_in = routines.save(
            connection,
            routine_id="brief:morning",
            name="Morning brief",
            instruction="Prepare the rep's day.",
            schedule=None,
            timezone="Asia/Kolkata",
            enabled=True,
            next_at=None,
            now=1791558000,
        )
        assert built_in.follows_rep
        assert db.migrate(connection) == []
