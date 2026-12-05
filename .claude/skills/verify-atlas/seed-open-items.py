"""Seed a verify-atlas run with what Operations' `Still open` and Marketing's `Going out` draw:
Atlas's open items, four started in a chat the user opened from Operations' page, one from Sales'
and one from no page, each with whose move it is, when it was opened, a deadline or none and a
Next check; and a Buffer post waiting on the user's yes, drafted in a chat Atlas started itself
through the user's Buffer connection (a hosted app, which names no connection that exists:
approving it fails with the engine's own reason and posts nothing).

Usage, from the repo root, in the run's container:

    infra/verify-linux/verify exec uv run python .claude/skills/verify-atlas/seed-open-items.py

then `reload`. It prints each item's id and the card's.
"""

import os
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any

from atlas import config
from atlas.store import approvals, chat_areas, custom_mcp, db, open_items, sessions, tasks
from atlas.work_areas import WorkArea

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own ~/.atlas.
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

DAY = 86_400.0
now = time.time()

# (the page the chat was started from, heading, whose move, people, days open, days to deadline)
ITEMS: list[tuple[WorkArea | None, str, str, list[str], float, float | None]] = [
    ("operations", "Office lease renewal", "user", ["Dana Reyes"], 6, 2),
    ("operations", "New laptop for Priya", "them", ["Sam Wu", "Priya Shah"], 3, None),
    ("operations", "Q1 offsite venue", "them", ["Brightclean"], 2, 9),
    ("operations", "Security review answers", "atlas", [], 0.1, None),
    ("sales", "Acme pilot order form", "them", ["Priya Shah"], 4, 5),
    (None, "Dentist appointment moved", "none", [], 1, None),
]


def a_chat(database: Any, area: WorkArea | None, source: Any = "chat") -> tasks.Task:
    """A finished turn of a chat started from `area`'s page (none: from no page)."""
    session_id = uuid.uuid4().hex
    model = config.language_model().model
    sessions.create_session(database, session_id, source=source, model=model, now=now - 7 * DAY)
    chat_areas.started_from(database, session_id, area=area, starter=None)
    asked = sessions.add_message(
        database, session_id, sessions.Message("user", "Keep track of it"), now=now - 7 * DAY
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=asked,
        instruction="Keep track of it",
        trigger=source,
        toolset="chat",
        owner="seed",
        now=now - 7 * DAY,
    )
    tasks.finish(database, task, "completed", now=now - 7 * DAY)
    return task


with closing(db.connect()) as database:
    made: list[str] = []
    chats: dict[WorkArea | None, tasks.Task] = {}
    for area, heading, whose, people, days_open, due in ITEMS:
        task = chats.get(area) or chats.setdefault(area, a_chat(database, area))
        opened = now - days_open * DAY
        item = open_items.add(
            database,
            {
                "goal_key": f"seed-open-{heading.lower().replace(' ', '-')}-{uuid.uuid4().hex[:6]}",
                "text": heading,
                "done_when": f"{heading}: settled.",
                "waiting_on": whose,
                "people": people,
                "check_at": now + DAY,
                "deadline": None if due is None else now + due * DAY,
            },
            evidence=f"Seeded: {heading}.",
            task_id=task.id,
            now=opened,
        )
        made.append(item.id)
    buffer = custom_mcp.save(
        database,
        name="Buffer",
        url="https://mcp.buffer.com/mcp",
        auth="oauth",
        tools=[],
        now=now - DAY,
        preset_id="buffer",
    )
    post = approvals.create_card(
        database,
        session_id=a_chat(database, None, source="job").session_id,
        tool_call_id=f"seeded-buffer-{uuid.uuid4().hex[:6]}",
        connection_id=buffer.id,
        account="Buffer",
        kind="tool.action",
        payload={
            "tool": "RunAppAction",
            "arguments": {
                "app": "custom_mcp",
                "connection": buffer.id,
                "action": "create_post",
                "arguments": {"text": "The winter launch is live: one banner in every size."},
            },
            "context": None,
        },
        summary="Post to Buffer: the winter launch is live",
        now=now - 3600,
    )
    made.append(post.id)
print("\n".join(made))
