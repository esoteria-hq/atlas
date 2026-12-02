"""A write's ids read as the names the same work read them by: an earlier step's answer naming
an object by its id gives that id its name, in the work's helpers' answers too; an id nothing read
names stays as it is."""

import json
import sqlite3
import uuid
from contextlib import closing

from atlas.store import read_names, sessions, tasks
from atlas.store.db import connect, transaction

ISSUE = "6f1c3a2e-8b9d-4c1e-9a7b-2d3e4f5a6b7c"
TEAM = "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"


def _task(database: sqlite3.Connection, parent: str | None = None) -> str:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="chat", model="gpt", now=1)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=1)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Comment on the issue",
        trigger="chat",
        toolset="chat",
        owner="atlas",
        now=1,
        parent_id=parent,
    ).id


def _read(database: sqlite3.Connection, task_id: str, output: object) -> None:
    database.execute(
        "INSERT INTO task_steps(task_id,call_id,name,arguments,status,output) "
        "VALUES(?,?,'linear_search','{}','completed',?)",
        (task_id, uuid.uuid4().hex, json.dumps(output)),
    )


def test_an_id_reads_as_the_name_an_answer_of_the_same_work_gave_it() -> None:
    with closing(connect()) as database, transaction(database):
        work = _task(database)
        helper = _task(database, parent=work)
        _read(database, helper, {"issues": [{"id": ISSUE, "identifier": "ENG-412", "title": "X"}]})
        _read(database, work, {"result": json.dumps({"team": {"id": TEAM, "name": "Engineering"}})})
        call = {"id": ISSUE, "fields": {"teamId": TEAM, "labelIds": ["l-1"], "title": "Fix"}}
        ids = read_names.ids_in(call)
        assert ids == {ISSUE, TEAM, "l-1"}
        assert read_names.names_read(database, work, ids) == {
            ISSUE: "ENG-412",
            TEAM: "Engineering",
        }
