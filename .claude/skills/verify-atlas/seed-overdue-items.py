"""Seed a verify-atlas run with Open items first discovery kept: made by a finished first-discovery
run, each its Next check hours past (the first 39 hours, each next one an hour less), so the
engine's next pass finds them all overdue at once, as after a deploy, and starts their Wake-ups a
few at a time (`proactive.next_check_wakes`).

Usage, from the repo root, in the run's container (`fixture hold-checks` first, so the checks stay
at work):

    infra/verify-linux/verify exec uv run python \
        .claude/skills/verify-atlas/seed-overdue-items.py [count]

It makes 8 items unless given a count, and prints each item's id, the most overdue first; run
again, it adds more.
"""

import os
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas import config
from atlas.store import db, open_items, sessions, tasks

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own ~/.atlas.
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 8
NAMES = ("Acme", "Globex", "Initech", "Umbrella", "Hooli", "Stark", "Wayne", "Wonka", "Tyrell")

now = time.time()
session_id = uuid.uuid4().hex
with closing(db.connect()) as database:
    with db.transaction(database):
        sessions.create_session(
            database, session_id, source="event", model=config.language_model().model, now=now - 60
        )
        asked = sessions.add_message(
            database,
            session_id,
            sessions.Message("user", "First look at recent mail"),
            now=now - 60,
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=asked,
            instruction="First look at recent mail",
            trigger="event",
            toolset="first_discovery",
            owner="seed",
            now=now - 60,
        )
        made = []
        for n in range(COUNT):
            name = NAMES[n % len(NAMES)] + ("" if n < len(NAMES) else f" {n}")
            item = open_items.add(
                database,
                {
                    "goal_key": f"seed-overdue-{n}-{session_id[:6]}",  # a second seed adds more
                    "text": f"{name} owes the signed PO for their pilot.",
                    "done_when": f"{name}'s signed PO is in.",
                    "next": f"Look for {name}'s signed PO.",
                    "waiting_on": "them",
                    "check_at": now + 3600,
                },
                evidence=f"{name}: I'll send the signed PO this week.",
                task_id=task.id,
                now=now - 60,
            )
            database.execute(
                "UPDATE open_items SET check_at=? WHERE id=?", (now - (39 - n) * 3600, item.id)
            )
            made.append(item.id)
        tasks.finish(database, task, "completed", now=now - 59)
print("\n".join(made))
