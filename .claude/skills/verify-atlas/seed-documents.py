"""Seed a verify-atlas run with one of each document Atlas writes, so Home's Atlas wrote and the
Documents page can be driven without a model key: a chat ("Dashboard creation") in which Atlas made
a web-page dashboard, a run of a "Pipeline check" routine that saved its report, a morning brief
whose run read an email thread and the calendar, and a post-meeting brief on the Globex call. Each
brief's run finished with the Atlas card the engine gives a built-in brief's run, so a run can show
a finished brief is a document, never a result card. Each is recorded the way the
engine records it (sessions, tasks, finished steps, published files and a routine through the
store; a routine's run and a brief edition by the same inserts the engine makes); nothing else is
touched.

Usage, from the repo root (then `$V reload`):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-documents.py

It prints the ids of the chat document, the routine report and the two briefs.
"""

import hashlib
import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from atlas import config
from atlas.api import brief_execution
from atlas.store import (
    db,
    execution_cards,
    meetings,
    published_files,
    routines,
    sessions,
    tasks,
)
from atlas.store.sessions import Source

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

DASHBOARD = """<!doctype html><html><head><meta charset="utf-8"><title>IPL winners</title>
<style>body{font:15px system-ui;margin:24px;color:#111}rect{fill:#2440ff}</style></head><body>
<h1>IPL: the last three seasons</h1>
<svg width="360" height="120" role="img" aria-label="Points of each season's winner">
<rect x="10" y="30" width="90" height="90"/><rect x="130" y="50" width="90" height="70"/>
<rect x="250" y="20" width="90" height="100"/></svg>
<table><tr><th>Season</th><th>Winner</th></tr><tr><td>2024</td><td>KKR</td></tr>
<tr><td>2025</td><td>RCB</td></tr><tr><td>2026</td><td>GT</td></tr></table></body></html>"""
REPORT = "# Pipeline check\n\nFour deals with no next step; one past its close date.\n"
BRIEF = "# First move\nCall Acme before their board meets at 2 pm.\n\n# The day\nGlobex at 2:30."
WRITE_UP = "# What was agreed\nGlobex wants the multi-year price in writing by Friday."


def task_in(
    database: sqlite3.Connection,
    source: Source,
    toolset: str,
    title: str,
    asked: str,
    now: float,
) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(
        database, session, source=source, model=config.language_model().model, now=now
    )
    sessions.set_title(database, session, title, source="rep")
    message = sessions.add_message(database, session, sessions.Message("user", asked), now=now)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=asked,
        trigger=source,
        toolset=toolset,
        owner="seed",
        now=now,
    )


def published(
    database: sqlite3.Connection, task: tasks.Task, name: str, words: str, now: float
) -> str:
    content = words.encode()
    file_id = published_files.publish(
        database,
        task_id=task.id,
        session_id=task.session_id,
        name=name,
        content=content,
        digest=hashlib.sha256(content).hexdigest(),
        now=now,
    ).id
    # Documents lists only files that reached the user: each seeded file was sent or linked.
    published_files.mark_sent(database, [file_id], now)
    return file_id


def brief_run(
    database: sqlite3.Connection,
    task: tasks.Task,
    routine_id: str,
    title: str,
    brief_id: str,
    now: float,
) -> None:
    """The brief's run finished, with its card shown: the built-in routine as the engine makes it
    (`brief_execution.ensure`), its run and card by the inserts `brief_execution` makes, and the
    card shown as the engine's surfacing shows it."""
    brief_execution.ensure(database, now)
    with db.transaction(database):
        database.execute(
            "INSERT INTO routine_runs VALUES(?,?,?,?,NULL)",
            (routine_id, task.id, now, "seed:" + uuid.uuid4().hex),
        )
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,definition_json,"
            "memory_scope) VALUES(?,?,?,?,'{}',?)",
            (task.id, routine_id, title, now, "brief:" + brief_id),
        )
    tasks.finish(database, task, "completed", now=now, result="")
    with db.transaction(database):
        execution_cards.surface(database, task.id, now)


def read(
    database: sqlite3.Connection, task: tasks.Task, call: str, tool: str, output: object
) -> None:
    tasks.start_step(database, task, call, tool, "{}")
    tasks.complete_step(database, task, call, json.dumps(output))


def pipeline_check(database: sqlite3.Connection, now: float) -> tasks.Task:
    """The weekly Pipeline check and its run. It carries its trigger, as every routine the user
    saves does: without one the app reads a weekly routine as one that runs once."""
    routine = routines.save(
        database,
        routine_id=None,
        name="Pipeline check",
        instruction="Read the pipeline",
        schedule="0 9 * * 1",
        timezone="UTC",
        enabled=True,
        next_at=None,
        now=now - 3600,
        trigger_json=json.dumps({"kind": "schedule", "cron": "0 9 * * 1", "timezone": None}),
    ).id
    run = task_in(database, "job", "routine", "Pipeline check", "Read the pipeline", now - 600)
    with db.transaction(database):
        database.execute(
            "INSERT INTO routine_runs(routine_id,task_id,scheduled_at,occurrence) VALUES(?,?,?,?)",
            (routine, run.id, now - 600, uuid.uuid4().hex),
        )
    return run


def main() -> None:
    now = time.time()
    today = datetime.now(config.rep_timezone() or UTC).date().isoformat()
    # One transaction: a task the engine saw half written, begun but not yet finished, would be
    # taken up and run as new work.
    with closing(db.connect()) as database, db.transaction(database):
        chat = task_in(
            database, "chat", "chat", "Dashboard creation", "Build me an IPL dashboard", now - 900
        )
        dashboard = published(database, chat, "IPL dashboard.html", DASHBOARD, now - 840)
        # Finished, so the engine's recovery doesn't take a seeded task up and run it.
        tasks.finish(database, chat, "completed", now=now - 840)

        run = pipeline_check(database, now)
        report = published(database, run, "Pipeline check.md", REPORT, now - 540)
        tasks.finish(database, run, "completed", now=now - 540)

        brief_task = task_in(
            database, "event", "brief", "Morning brief", "Write the morning brief", now - 300
        )
        read(
            database,
            brief_task,
            "seed-thread",
            "ReadEmailThread",
            {
                "thread_id": "seed-acme",
                "subject": "Re: Acme renewal",
                "messages": [{"message_id": "m1", "from": "Priya Shah", "date": today}],
            },
        )
        read(
            database,
            brief_task,
            "seed-calendar",
            "ListCalendarEvents",
            {
                "events": [
                    {
                        "event_id": "seed-globex",
                        "title": "Globex renewal call",
                        "start": f"{today}T09:00:00+00:00",
                        "all_day": False,
                    }
                ]
            },
        )
        brief = uuid.uuid4().hex
        with db.transaction(database):
            database.execute(
                "INSERT INTO briefs(id,kind,occurrence,meeting_id,starts_at,for_date,title,"
                "created_at,task_id,skill_id,skill_version,body) VALUES(?,'morning',?,NULL,NULL,"
                "?,'Two renewals need you before noon',?,?,'bundled:morning-brief','seed',?)",
                (brief, brief, today, now - 240, brief_task.id, BRIEF),
            )
        brief_run(database, brief_task, "brief:morning", "Morning brief", brief, now - 240)

        post_task = task_in(
            database, "event", "brief", "Post-meeting brief", "Write up the Globex call", now - 120
        )
        # The call itself, as a recording made off the calendar registers it.
        meetings.save_meeting(
            database,
            {
                "id": "seed-globex",
                "title": "Globex renewal call",
                "start": f"{today}T09:00:00+00:00",
                "end": f"{today}T09:30:00+00:00",
                "attendees": [],
                "off_calendar": True,
            },
            connection_id=None,
        )
        post = uuid.uuid4().hex
        with db.transaction(database):
            database.execute(
                "INSERT INTO briefs(id,kind,occurrence,meeting_id,starts_at,for_date,title,"
                "meeting_title,created_at,task_id,skill_id,skill_version,body)"
                " VALUES(?,'post',?,'seed-globex',?,?,'Post-meeting brief: Globex renewal call',"
                "'Globex renewal call',?,?,'bundled:post-meeting-brief','seed',?)",
                (post, post, f"{today}T09:00:00+00:00", today, now - 60, post_task.id, WRITE_UP),
            )
        brief_run(database, post_task, "brief:post", "Post-meeting brief", post, now - 60)
    print(
        json.dumps(
            {
                "chat_document": dashboard,
                "routine_report": report,
                "brief": brief,
                "post_meeting_brief": post,
            }
        )
    )


main()
