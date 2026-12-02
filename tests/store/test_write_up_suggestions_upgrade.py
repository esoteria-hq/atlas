"""A write-up read into parts before Atlas found its moments reads back as never asked for them
(None), not as asked and found nothing ([])."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import db, write_ups

MIGRATION = "202610231000_atlas_writes_its_suggestions.sql"
NOW = 1791558000


@pytest.mark.no_database
def test_parts_read_before_suggestions_have_none_rather_than_empty(tmp_path: Path) -> None:
    previous = tmp_path / "previous-migrations"
    previous.mkdir()
    for migration in db.MIGRATIONS.glob("*.sql"):
        if migration.name != MIGRATION:
            shutil.copy(migration, previous / migration.name)
    shutil.copy(db.MIGRATIONS / "batches.json", previous / "batches.json")
    with closing(db.open_database()) as connection:
        db.migrate(connection, previous)
        old_parts(connection)

        assert db.migrate(connection) == [MIGRATION]

        parts = write_ups.of_meeting(connection, "m1")
        assert parts is not None
        assert parts.moments is None


def old_parts(connection: sqlite3.Connection) -> None:
    """A meeting written up and read into parts before the suggestions were kept."""
    with db.transaction(connection):
        connection.execute(
            "INSERT INTO sessions(id,source,model,started_at,last_activity_at)"
            " VALUES('s1','job','model',?,?)",
            (NOW, NOW),
        )
        connection.execute(
            "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
            "result,created_at,updated_at) VALUES('t1','s1',1,'Write it up','event','brief',"
            "'completed','## Outcome',?,?)",
            (NOW, NOW),
        )
        connection.execute(
            "INSERT INTO meetings(id,snapshot) VALUES('m1',?)",
            (json.dumps({"id": "m1", "title": "Acme renewal"}),),
        )
        connection.execute(
            "INSERT INTO briefs(id,kind,occurrence,meeting_id,for_date,title,created_at,task_id,"
            "skill_id,skill_version,body) VALUES('w1','post','o','m1','2026-10-09',"
            "'Post-meeting brief: Acme renewal',?,'t1','meeting-write-up','1','## Outcome')",
            (NOW,),
        )
        connection.execute(
            "INSERT INTO write_up_parts(write_up_id,state,summary,decisions,risks,unbacked,"
            "created_at) VALUES('w1','ready','Priya takes it to the board.','[]','[]','[]',?)",
            (NOW,),
        )
