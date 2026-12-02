"""Seed a verify-atlas run with a day of Atlas's work, so What Atlas did (the page) can be
driven without a model key: five chat questions Atlas answered, a few minutes
apart, and one result of Atlas's own check ("Wingtip is hiring 40 sales reps"), a row in Home's
Today's output. Each is recorded the way the engine records it (sessions, tasks finished with
their answers through the store, each answer a `SendToUser` message as a chat's run sends it;
the result's card by the insert the engine makes); nothing else is touched.

Usage, from the repo root (then `$V reload`):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-day.py

It prints the result card's task id.
"""

import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas import config
from atlas.store import db, sessions, tasks
from atlas.store.sessions import Source

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

QUESTIONS = [
    ("Who signs off on Acme's renewal?", "Priya Shah, their VP of Operations."),
    ("Which Nordic accounts went quiet?", "Fabrikam and Litware, both over two weeks."),
    ("When does Globex renew?", "On 1 December, with a 60-day notice window."),
    ("What did Contoso ask for last week?", "Q1 seat numbers for 40 more seats."),
    ("Is the Acme pilot on track?", "Yes: kickoff held, security review Thursday."),
]


def asked(
    database: sqlite3.Connection, source: Source, title: str, words: str, now: float
) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(
        database, session, source=source, model=config.language_model().model, now=now
    )
    sessions.set_title(database, session, title, source="rep")
    message = sessions.add_message(database, session, sessions.Message("user", words), now=now)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=words,
        trigger=source if source == "chat" else "event",
        toolset="chat" if source == "chat" else "proactive",
        owner="seed",
        now=now,
    )


def said(database: sqlite3.Connection, task: tasks.Task, answer: str, at: float) -> None:
    """Atlas's answer as a chat's run sends it: a private model call whose one SendToUser call
    ends the turn, and that call's result."""
    call = f"seed-{task.id}"
    arguments = json.dumps({"content": answer, "end_turn": True})
    for message in (
        sessions.Message(
            "assistant",
            "",
            tool_calls=[sessions.ToolCall(call, "SendToUser", arguments)],
            display_metadata=sessions.DisplayMetadata(private=True),
        ),
        sessions.Message(
            "tool",
            json.dumps({"sent": True, "turn": "ended"}),
            tool_call_id=call,
            tool_name="SendToUser",
            display_metadata=sessions.DisplayMetadata(ok=True),
        ),
    ):
        sessions.add_message(database, task.session_id, message, now=at, task_id=task.id)


def main() -> None:
    now = time.time()
    # One transaction: a task the engine saw half written, begun but not yet finished, would be
    # taken up and run as new work.
    with closing(db.connect()) as database, db.transaction(database):
        for minutes, (question, answer) in enumerate(QUESTIONS, start=2):
            at = now - minutes * 60
            task = asked(database, "chat", question, question, at)
            said(database, task, answer, at + 5)
            tasks.finish(database, task, "completed", now=at + 5, result=answer)

        at = now - 60
        work = asked(database, "event", "Wingtip check", "Look into Wingtip", at)
        with db.transaction(database):
            database.execute(
                "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
                "origin_id,visible,communication,category,category_reason) "
                "VALUES(?,NULL,?,?,'check','wingtip',1,?,'answer','')",
                (
                    work.id,
                    "Wingtip is hiring 40 sales reps",
                    at,
                    "Wingtip posted 40 sales roles this week. Rosa Lima leads the team.",
                ),
            )
        tasks.finish(database, work, "completed", now=at + 5, result="Published the card.")
    print(json.dumps({"result_card": work.id}))


main()
