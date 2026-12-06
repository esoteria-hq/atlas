"""Seed a verify-atlas run with what Operations' `Still open` and Marketing's `Going out` draw:
Atlas's open items, four started in a chat the user opened from Operations' page, one from Sales'
and one from no page, each with whose move it is, when it was opened, a deadline or none and a
Next check; and five Marketing cards waiting on the user's yes. Four publish or send: an email
to a trade editor, two Buffer posts through the user's Buffer connection (a hosted app, so the
posts are Marketing's by their app) and a Slack message to #launch. The fifth, the oldest, is a
CRM change that does neither. Needs you shows a page's first two cards (the newest, with no money
on any), so Marketing's `Going out` lists the second Buffer post and the Slack message and leaves
the CRM change out.

Each card is drafted in a piece of Atlas's own work of its own, as seed-world.py's are: a chat's
cards are decided in that chat and never reach Needs you, and two cards of one kind in one work
would join one group. The email, the Slack message and the CRM change are Marketing's because
their work was started from Marketing's page. Every card names a connection that doesn't exist:
approving one fails with the engine's own reason and sends nothing.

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
ACCOUNT = "dana@northwind.io"
NOWHERE = "seeded-connection"

type Json = dict[str, Any]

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


def buffer_post(connection: str, text: str) -> Json:
    """A post through the Buffer connection `connection`, as Atlas's RunAppAction asks for it."""
    return {
        "tool": "RunAppAction",
        "arguments": {
            "app": "custom_mcp",
            "connection": connection,
            "action": "create_post",
            "arguments": {"text": text},
        },
        "context": None,
    }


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
    # (the page its work was started from, kind, connection, account, summary, payload, minutes
    # ago), newest first.
    marketing: list[tuple[WorkArea | None, approvals.CardKind, str, str, str, Json, int]] = [
        (
            "marketing",
            "email.send",
            NOWHERE,
            ACCOUNT,
            "Email to editor@saasweekly.example: Northwind's winter launch",
            {
                "to": ["editor@saasweekly.example"],
                "cc": [],
                "bcc": [],
                "subject": "Northwind's winter launch",
                "body": "Hi,\n\nOur winter launch is out today; the press kit is attached.\n\nDana",
                "attachments": [],
            },
            30,
        ),
        (
            None,
            "tool.action",
            buffer.id,
            "Buffer",
            "Post to Buffer: the winter launch is live",
            buffer_post(buffer.id, "The winter launch is live: one banner in every size."),
            60,
        ),
        (
            None,
            "tool.action",
            buffer.id,
            "Buffer",
            "Post to Buffer: webinar sign-ups are open",
            buffer_post(buffer.id, "Sign-ups are open for Thursday's launch webinar."),
            90,
        ),
        (
            "marketing",
            "slack.send",
            NOWHERE,
            ACCOUNT,
            "Slack to #launch: banners are live",
            {
                "workspace": "Northwind",
                "workspace_address": "northwind.slack.com",
                "destination": {
                    "channel_id": "C0LAUNCH",
                    "label": "#launch",
                    "kind": "channel",
                    "shared": False,
                    "members": 9,
                },
                "thread": None,
                "text": "The winter launch banners are live on every channel.",
                "people": {},
                "channels": {},
                "files": [],
            },
            120,
        ),
        (
            "marketing",
            "crm.change",
            NOWHERE,
            ACCOUNT,
            "Change Wingtip webinar in HubSpot: stage to Qualified",
            {
                "crm": "HubSpot",
                "subject": "deal",
                "word": "deal",
                "crm_id": "18273699",
                "name": "Wingtip webinar",
                "old": {"stage": "New"},
                "stage": "Qualified",
                "note": "Rosa signed up for Thursday's webinar.",
                "stages": ["New", "Qualified", "Closed won"],
            },
            150,
        ),
    ]
    for area, kind, connection, account, summary, payload, ago in marketing:
        card = approvals.create_card(
            database,
            session_id=a_chat(database, area, source="job").session_id,
            tool_call_id=f"seeded-marketing-{uuid.uuid4().hex[:6]}",
            connection_id=connection,
            account=account,
            kind=kind,
            payload=payload,
            summary=summary,
            now=now - ago * 60,
        )
        made.append(card.id)
print("\n".join(made))
