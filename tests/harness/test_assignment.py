"""A Subagent's assignment says where its task came from, labelled by origin: the user's own
words, a routine the user accepted, or Atlas's own look at a change. Never "Parent request"."""

import json
import re
import sqlite3
from contextlib import closing

from atlas.harness.assignment import instructions, origin
from atlas.store import routines, task_directions, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session

NOW = 1_791_558_000.0


def _task(
    database: sqlite3.Connection,
    text: str,
    trigger: str,
    *,
    session: str | None = None,
    parent_id: str | None = None,
) -> tasks.Task:
    session = session or text[:8]
    create_session(database, session, source="chat", model="gpt-6-luna", now=NOW)
    message_id = add_message(database, session, Message("user", text), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message_id,
        instruction=text,
        trigger=trigger,
        toolset="chat",
        owner="test",
        now=NOW,
        parent_id=parent_id,
    )


def test_a_chat_task_quotes_the_users_own_words_oldest_first() -> None:
    with closing(connect()) as database:
        root = _task(database, "Find out when Acme renews", "chat")
        task_directions.add_authority(database, root.id, "Find out when Acme renews", now=NOW)
        task_directions.add_authority(database, root.id, "In Spanish, please", now=NOW + 60)
        child = _task(database, "Read Acme's terms", "job", session="child", parent_id=root.id)

        said = origin(database, child)

    assert said == "The user asked: “Find out when Acme renews”, then “In Spanish, please”"


def test_a_routine_run_names_the_routine_the_user_accepted_not_the_user() -> None:
    with closing(connect()) as database:
        routine = routines.save(
            database,
            routine_id="weekly",
            name="Weekly pipeline",
            instruction="Summarise the pipeline every Monday",
            schedule="0 9 * * 1",
            timezone="UTC",
            enabled=True,
            next_at=None,
            now=NOW,
        )
        run = _task(database, routine.instruction, "job")
        database.execute(
            "INSERT INTO routine_runs (routine_id,task_id,scheduled_at,occurrence)"
            " VALUES (?,?,?,?)",
            (routine.id, run.id, NOW, "2026-10-12"),
        )

        said = origin(database, run)

    assert said == "A routine the user accepted: Summarise the pipeline every Monday"


def test_atlas_own_look_names_the_change_with_its_source_and_time() -> None:
    with closing(connect()) as database:
        look = _task(database, "Provide useful proactive help", "event")
        database.execute(
            "INSERT INTO proactive_observations (id,source,connection_id,resource,version,"
            "occurred_at,received_at,context_json,task_id) VALUES (?,?,?,?,?,?,?,?,?)",
            ("o1", "gmail", "google-1", "thread-9", "v1", NOW, NOW, json.dumps({}), look.id),
        )

        said = origin(database, look)

    assert said.startswith("Atlas's own look at a change: gmail thread-9")
    assert "2026-10-09" in said


def test_the_assignment_labels_its_origin_and_never_says_the_rep() -> None:
    with closing(connect()) as database:
        root = _task(database, "Research Acme", "chat")
        task_directions.add_authority(database, root.id, "Research Acme", now=NOW)

        told = instructions(database, root, "Read acme.com")

    assert told.startswith("Your assignment: Read acme.com\nWhere this comes from:")
    assert "Where this comes from: The user asked: “Research Acme”. This is context" in told
    assert "Parent request" not in told
    assert "accepted quote" not in told
    assert not re.search(r"\brep\b", told)
