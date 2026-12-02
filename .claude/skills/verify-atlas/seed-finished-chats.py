"""Seed a verify-atlas run with many finished chats, each holding one task that ran to its end, so
deleting a chat (or Forget everything) deletes a task and asks the cloud computer to clean it up.
Each chat records one turn the way the engine does: the user's message, the task, Atlas's private
model call sending one message, its result, and the task finished completed. Nothing else is
touched.

Usage, from the repo root (then `$V reload`):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-finished-chats.py \
        [count]

In the Linux container: `infra/verify-linux/verify exec uv run python <this file> [count]`.
It makes `count` chats (40 unless given), titled `Finished chat 01` and on, and prints how many.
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

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own ~/.atlas.
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 40


def seed_chat(database: sqlite3.Connection, number: int, now: float) -> None:
    session_id = uuid.uuid4().hex
    asked_at = now - 3600 + number
    said = f"Here is the summary for request {number:02d}."
    sessions.create_session(
        database, session_id, source="chat", model=config.language_model().model, now=asked_at
    )
    sessions.set_title(database, session_id, f"Finished chat {number:02d}", source="rep")
    asked = sessions.add_message(
        database,
        session_id,
        sessions.Message("user", f"Summarise request {number:02d}"),
        now=asked_at,
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=asked,
        instruction=f"Summarise request {number:02d}",
        trigger="chat",
        toolset="chat",
        owner="seed",
        now=asked_at,
    )
    call, arguments, result = "seed-said", {"content": said}, {"sent": True}
    sessions.add_message(
        database,
        session_id,
        sessions.Message(
            "assistant",
            "",
            tool_calls=[sessions.ToolCall(call, "SendToUser", json.dumps(arguments))],
            display_metadata=sessions.DisplayMetadata(private=True),
        ),
        now=asked_at + 1,
        task_id=task.id,
    )
    tasks.start_step(database, task, call, "SendToUser", json.dumps(arguments))
    tasks.complete_step(database, task, call, json.dumps(result))
    sessions.add_message(
        database,
        session_id,
        sessions.Message(
            "tool",
            json.dumps(result),
            tool_call_id=call,
            tool_name="SendToUser",
            display_metadata=sessions.DisplayMetadata(ok=True),
        ),
        now=asked_at + 1,
        task_id=task.id,
    )
    tasks.finish(database, task, "completed", now=asked_at + 2, result=said)


def main() -> None:
    now = time.time()
    with closing(db.connect()) as database:
        for number in range(1, COUNT + 1):
            # One transaction a chat: a task the engine saw begun but not finished would run.
            with db.transaction(database):
                seed_chat(database, number, now)
    print(json.dumps({"chats": COUNT}))


main()
