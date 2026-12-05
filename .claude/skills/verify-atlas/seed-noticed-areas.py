"""Seed a verify-atlas run with the work Marketing's and Operations' `Atlas noticed` look for, so
their pages offer Weekly competitor brief and Overdue tasks without a model or the web:

- Fieldline's Rolodex page at `fieldline.com`, labelled a competitor on the user's word (both
  added to the page seed-deal-stages.py wrote, when it ran first), and a routine watching
  `www.fieldline.com/pricing` whose runs read it three days ago and again yesterday, changed;
- four Open items past their deadline, made by a finished chat.

Usage, from the repo root, in the run's container:

    infra/verify-linux/verify exec uv run python .claude/skills/verify-atlas/seed-noticed-areas.py

It prints the evidence of each suggestion the engine's code finds (none on an engine without these
two templates), then `$V reload`.
"""

import datetime
import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas import config
from atlas.store import db, open_items, routine_suggestions, routines, sessions, tasks
from atlas.store.rolodex_pages import Change, read, write
from atlas.store.rolodex_people import with_top_block
from atlas.store.rolodex_top_block import split_page, top_fields

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own ~/.atlas.
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

DAY = 86_400.0
PRICING = "https://www.fieldline.com/pricing"
LATE = (
    ("Acme owes the signed PO for their pilot.", 6),
    ("Initech owes the security review.", 3),
    ("Send Globex the revised SOW.", 2),
    ("Umbrella owes the W-9.", 1),
)


def finished_task(database: sqlite3.Connection, asked: str, at: float) -> tasks.Task:
    session_id = uuid.uuid4().hex
    sessions.create_session(
        database, session_id, source="event", model=config.language_model().model, now=at
    )
    message = sessions.add_message(database, session_id, sessions.Message("user", asked), now=at)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction=asked,
        trigger="schedule",
        toolset="routine",
        owner="seed",
        now=at,
    )
    tasks.finish(database, task, "completed", now=at + 1)
    return task


def watched_run(
    database: sqlite3.Connection, routine_id: str, trigger: dict[str, object], page: str, at: float
) -> None:
    task = finished_task(database, "Tell me what changed on Fieldline's pricing page.", at)
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,definition_json)"
        " VALUES(?,?,?,?,?)",
        (task.id, routine_id, "Fieldline pricing watch", at, json.dumps({"trigger": trigger})),
    )
    database.execute(
        "INSERT INTO routine_progress(task_id,quiet,observation) VALUES(?,1,?)", (task.id, page)
    )


def fieldline_a_competitor() -> Change:
    path = "companies/fieldline.md"
    page = read(path)
    if page is None:
        fields: dict[str, object] = {
            "kind": "company",
            "name": "Fieldline",
            "domains": ["fieldline.com"],
        }
        body, base = "\n# Fieldline\n", None
    else:
        raw, body = split_page(page.text)
        fields = dict(top_fields(raw or "") or {})
        base = page.version
    for key, value in (("domains", "fieldline.com"), ("labels", "competitor")):
        held = list(fields.get(key) or [])
        fields[key] = held if value in held else [*held, value]
    fields["updated"] = datetime.date.today()
    return Change(path, with_top_block(fields, body), base)


def main() -> None:
    now = time.time()
    write(
        [fieldline_a_competitor()],
        by="atlas",
        why="seed-noticed-areas.py",
        users_word="Fieldline is a competitor.",
        from_code=True,
    )
    trigger: dict[str, object] = {
        "kind": "schedule",
        "cron": "0 9 * * *",
        "timezone": "UTC",
        "watches": [{"kind": "page", "url": PRICING}],
    }
    with closing(db.connect()) as database:
        with db.transaction(database):
            routine = routines.save(
                database,
                routine_id=None,
                name="Fieldline pricing watch",
                instruction="Tell me what changed on Fieldline's pricing page.",
                schedule="0 9 * * *",
                timezone="UTC",
                enabled=True,
                next_at=now + 7 * DAY,
                now=now - 4 * DAY,
                trigger_json=json.dumps(trigger),
            )
            watched_run(database, routine.id, trigger, "Team $40 a seat.", now - 3 * DAY)
            watched_run(database, routine.id, trigger, "Team $55 a seat.", now - DAY)
            chat = finished_task(database, "Keep track of what I'm owed.", now - 30 * DAY)
            for text, days in LATE:
                open_items.add(
                    database,
                    {
                        "goal_key": f"seed-late-{uuid.uuid4().hex[:8]}",
                        "text": text,
                        "done_when": "It is done.",
                        "waiting_on": "them",
                        "check_at": now + DAY,
                        "deadline": now - days * DAY,
                    },
                    evidence=text,
                    task_id=chat.id,
                    now=now - 30 * DAY,
                )
        for found in routine_suggestions.suggestions(database, now=now):
            print(f"{found.template.name}: {found.evidence}")


if __name__ == "__main__":
    main()
