"""An unacknowledged notice leased before the settle upgrade can still reach another Device."""

import shutil
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import notifications
from atlas.store.db import MIGRATIONS, migrate, open_database


@pytest.mark.no_database
def test_a_notice_already_leased_before_upgrade_is_not_held_for_comparison(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(notifications, "SETTLE", 120.0)
    before = tmp_path / "before-settle"
    before.mkdir()
    for migration in MIGRATIONS.glob("*.sql"):
        if migration.name < "202611021500_notifications_wait_for_the_settle.sql":
            shutil.copy(migration, before)
    with closing(open_database()) as database:
        migrate(database, before)
        database.execute(
            "INSERT INTO sessions(id,source,model,started_at,last_activity_at,message_count)"
            " VALUES('chat','chat','',1,1,1)"
        )
        database.execute(
            "INSERT INTO messages(id,session_id,role,content,created_at)"
            " VALUES(1,'chat','user','Reply?',1)"
        )
        database.execute(
            "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
            "wait_reason,created_at,updated_at)"
            " VALUES('task','chat',1,'Reply?','chat','chat','waiting','answer',1,1)"
        )
        database.execute(
            "INSERT INTO task_notifications(id,task_id,session_id,kind,heading,created_at,unasked,"
            "device_id,lease_until) VALUES('notice',?,'chat','question','Reply?',1,1,'mac',150)",
            ("task",),
        )
        migrate(database)
        assert notifications.claim(database, "windows", None, 149) == []
        assert [notice["id"] for notice in notifications.claim(database, "windows", None, 151)] == [
            "notice"
        ]
