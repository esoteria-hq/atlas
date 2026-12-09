"""Seed a verify-atlas run with demonstrations the user discarded whose recording's delete on the
cloud computer is still owed (`cleanup_pending`), each in its own chat with a finished task, as a
Discard leaves one when the machine didn't answer. The teaching loop retries each delete on its
next pass. With `--read`, prints each demonstration's state, whether its delete is owed and why.

Usage, from the repo root (in the Linux container, `infra/verify-linux/verify exec uv run python
<this file> [count | --read]`):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-demonstrations.py \
        [count]

It makes `count` demonstrations (3 unless given), `Discarded demo 1` and on, and prints how many.
"""

import json
import os
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas import config
from atlas.store import db, demonstrations, sessions, tasks

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own ~/.atlas.
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")


def seed(count: int) -> None:
    now = time.time()
    with closing(db.connect()) as database:
        for number in range(1, count + 1):
            with db.transaction(database):
                session_id = uuid.uuid4().hex
                sessions.create_session(
                    database,
                    session_id,
                    source="chat",
                    model=config.language_model().model,
                    now=now,
                )
                sessions.set_title(database, session_id, f"Discarded demo {number}", source="rep")
                asked = sessions.add_message(
                    database, session_id, sessions.Message("user", "Open the CRM"), now=now
                )
                task = tasks.begin(
                    database,
                    session_id=session_id,
                    message_id=asked,
                    instruction="Open the CRM",
                    trigger="chat",
                    toolset="chat",
                    owner="seed",
                    now=now,
                )
                tasks.finish(database, task, "completed", now=now + 1, result="Opened.")
            demonstrations.create(
                database,
                id=f"demo-{number}",
                session_id=session_id,
                task_id=task.id,
                epoch=task.epoch,
                goal="",
                state="cancelled",
                started_at=now,
                deadline=now + 600,
                cleanup_pending=1,
            )
    print(json.dumps({"demonstrations": count}))


def read() -> None:
    with closing(db.connect()) as database:
        rows = database.execute(
            "SELECT id, state, cleanup_pending, detail FROM demonstrations ORDER BY id"
        ).fetchall()
    print(
        json.dumps([dict(zip(("id", "state", "owed", "detail"), row, strict=True)) for row in rows])
    )


if sys.argv[1:] == ["--read"]:
    read()
else:
    seed(int(sys.argv[1]) if len(sys.argv) > 1 else 3)
