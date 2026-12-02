"""A profile's write-ups read into parts before promises named the user and risks said their
basis read back in the new shape: the user's own promises as "user", each with no condition, and
each risk as Atlas's own reading, on the meeting's page and in the meeting's kept wake-up."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import db, write_ups
from atlas.store.write_ups import Promise, Risk

MIGRATION = "202610161809_write_up_promises_name_the_user.sql"
NOW = 1791558000


@pytest.mark.no_database
def test_stored_parts_read_back_with_the_user_named_and_risks_as_atlass_reading(
    tmp_path: Path,
) -> None:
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
        assert parts.risks == [Risk("The board may not meet in time.", "inferred", None)]
        assert parts.promises == [
            Promise(
                "user",
                "Priya",
                "Send the price",
                "I'll send the price",
                None,
                "Friday",
                "atlas",
                None,
            ),
            Promise(
                "theirs",
                "Priya",
                "Confirm the date",
                "I will confirm the date",
                None,
                None,
                None,
                None,
            ),
        ]
        (kept,) = connection.execute(
            "SELECT context_json FROM proactive_observations WHERE id = 'o1'"
        ).fetchone()
        validated = json.loads(kept)["validated_parts"]
        assert [p["whose"] for p in validated["promises"]] == ["user", "theirs"]
        assert [p["condition"] for p in validated["promises"]] == [None, None]
        assert validated["risks"] == [
            {"text": "The board may not meet in time.", "basis": "inferred", "quote": None}
        ]
        assert json.loads(kept)["event"] == "meeting.write_up.ready"


def old_parts(connection: sqlite3.Connection) -> None:
    """A meeting written up and read into parts the way they were kept before the change."""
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
            "created_at) VALUES('w1','ready','Priya takes it to the board.','[]',?,'[]',?)",
            (json.dumps(["The board may not meet in time."]), NOW),
        )
        connection.executemany(
            "INSERT INTO meeting_promises(write_up_id,position,meeting_id,whose,who,task,quote,"
            "due,doer,needs) VALUES('w1',?,'m1',?,'Priya',?,?,?,?,NULL)",
            [
                (0, "rep", "Send the price", "I'll send the price", "Friday", "atlas"),
                (1, "theirs", "Confirm the date", "I will confirm the date", None, None),
            ],
        )
        validated = {
            "write_up_id": "w1",
            "summary": "Priya takes it to the board.",
            "decisions": [],
            "risks": ["The board may not meet in time."],
            "promises": [
                {"whose": "rep", "who": "Priya", "task": "Send the price"},
                {"whose": "theirs", "who": "Priya", "task": "Confirm the date"},
            ],
            "unbacked": [],
        }
        connection.execute(
            "INSERT INTO proactive_observations(id,source,connection_id,resource,version,"
            "occurred_at,received_at,context_json) VALUES('o1','atlas.meeting','local','m1',"
            "'w1',?,?,?)",
            (
                NOW,
                NOW,
                json.dumps({"event": "meeting.write_up.ready", "validated_parts": validated}),
            ),
        )
