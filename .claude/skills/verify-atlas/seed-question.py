"""Seed a verify-atlas run with a chat whose own task waits on the user's answer to Atlas's
question, so a question in a chat can be answered (said or pressed) without a model key. In a
chat Atlas asks through a SendToUser widget, one question sent last, which ends the turn
(docs/adr/2026-11-02-a-question-goes-last-and-ends-the-turn.md), so this records one turn the way
the engine does: the user's message, the task, Atlas's private model call sending a message and
then the widget, each call's result and completed step, and the task finished as waiting on
"answer". Nothing else is touched.

Usage, from the repo root (then `$V reload` and open the chat from the rail's Chats):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-question.py \
        [title] [--multi]

It prints the session's and the task's ids. The chat is titled "Acme renewal" unless given one; its
message reads "I've started the renewal from Acme's terms." and its widget asks "Which contract
version should the renewal follow?" with "Current" (primary, answering "Follow the current
contract") and "Previous", and takes the user's own words. `--multi` asks "Who should sign it?"
with "Marcus" and "Priya" instead, several picks allowed, one a line.
"""

import json
import os
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

from atlas import config
from atlas.store import db, sessions, tasks

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

ARGUMENTS = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
TITLE = ARGUMENTS[0] if ARGUMENTS else "Acme renewal"
SAID = "I've started the renewal from Acme's terms."
WIDGET: dict[str, Any] = (
    {
        "prompt": "Who should sign it?",
        "options": [{"label": "Marcus"}, {"label": "Priya"}],
        "multiSelect": True,
        "allowCustom": True,
    }
    if "--multi" in sys.argv
    else {
        "prompt": "Which contract version should the renewal follow?",
        "options": [
            {"label": "Current", "value": "Follow the current contract", "style": "primary"},
            {"label": "Previous", "value": "Follow the previous contract"},
        ],
        "allowCustom": True,
    }
)
# Each call as the model made it, and its result as SendToUser answers it.
CALLS = [
    ("seed-said", {"content": SAID}, {"sent": True}),
    (
        "seed-ask",
        {"type": "widget", "widget": WIDGET},
        {"message": "Asked the user; the user's answer carries this work on.", "turn": "ended"},
    ),
]


def main() -> None:
    now = time.time()
    session_id = uuid.uuid4().hex
    # One transaction: a task the engine saw half written, begun but not yet finished, would be
    # taken up and run as new work.
    with closing(db.connect()) as database, db.transaction(database):
        sessions.create_session(
            database, session_id, source="chat", model=config.language_model().model, now=now - 60
        )
        sessions.set_title(database, session_id, TITLE, source="rep")
        asked = sessions.add_message(
            database, session_id, sessions.Message("user", "Draft the Acme renewal"), now=now - 60
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=asked,
            instruction="Draft the Acme renewal",
            trigger="chat",
            toolset="chat",
            owner="seed",
            now=now - 60,
        )
        # A chat's run talks only through SendToUser: its own words and calls are private.
        sessions.add_message(
            database,
            session_id,
            sessions.Message(
                "assistant",
                "",
                tool_calls=[
                    sessions.ToolCall(call, "SendToUser", json.dumps(arguments))
                    for call, arguments, _ in CALLS
                ],
                display_metadata=sessions.DisplayMetadata(private=True),
            ),
            now=now - 59,
            task_id=task.id,
        )
        for call, arguments, result in CALLS:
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
                now=now - 59,
                task_id=task.id,
            )
        tasks.finish(database, task, "waiting", now=now - 59, wait_reason="answer")
    print(json.dumps({"session_id": session_id, "task_id": task.id}))


main()
