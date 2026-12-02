"""Seed a verify-atlas run with what the Cards log reads (features/proactivity.md, The Cards log):
eight Wake-ups of Atlas's own work, each started by an email from someone on a thread of its own
and each holding a reply drafted for the user's yes (so Needs you is longer than the window), one
Finding of Atlas's own work on Home's Today, and an email the Decision model left asleep that the
user then answered themselves (a miss, its words kept as a notice keeps them for a day, which
`atlas trace misses` turns into a noise-eval case). Each is recorded the way the engine records it
(`observations.receive` and `admit`, the Wake-up's card as `proactive.events.enqueue` inserts it,
`approvals.create_card` and `action_reviews.bind`), all in one transaction, and every task waits
on the user or is done, so the engine runs none of it. No model and no account: a draft's Send
fails on its made-up connection and sends nothing.

Usage, from the repo root (in the Linux container, `infra/verify-linux/verify exec uv run python
…`), then `$V reload`:

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-cards-log.py

It prints each draft's card id by its sender, the Finding's task id and the miss's thread."""

import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing

from atlas import config
from atlas.store import action_reviews, approvals, db, observations, sessions, tasks

# Writes test data, so only into the profile ATLAS_HOME names, never the developer's own ~/.atlas.
if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home (.verify/<run>/home).")

SENDERS = [
    ("Priya Shah", "priya@acme.com", "Acme pilot pricing"),
    ("Sam Lee", "sam@globex.com", "Globex renewal date"),
    ("Nina Patel", "nina@fabrikam.com", "Fabrikam intro call"),
    ("Marcus Lee", "marcus@contoso.com", "Contoso security review"),
    ("Elena Ruiz", "elena@northwind.com", "Northwind order form"),
    ("Rosa Lima", "rosa@wingtip.com", "Wingtip hiring plan"),
    ("Taylor Kim", "taylor@monk.com", "Monk onboarding"),
    ("Olivia Park", "olivia@tessellate.com", "Tessellate diligence"),
]


# The words of the email the Decision model left asleep, kept a day as a notice keeps them.
BOARD_PACK = (
    "Hi, the board meets Friday. Can you send me the Q4 pipeline numbers for the board pack by"
    " Thursday noon? I need your forecast for the Northwind and Globex deals in it."
)


def change(
    database: sqlite3.Connection,
    thread: str,
    sender: str,
    subject: str,
    at: float,
    *,
    mine: bool,
    words: str | None = None,
) -> str:
    """The email as a notice keeps it: its header, and its thread's words when `words` are
    given."""
    version = uuid.uuid4().hex
    message = {"thread_id": thread, "subject": subject, "sender": {"address": sender}}
    context: dict[str, object] = {"message": message, "from_user": mine}
    if words is not None:
        context["current_thread"] = {
            "messages": [
                {
                    "message_id": version,
                    "sender": f"Acme CFO <{sender}>",
                    "to": "Me <me@example.com>",
                    "subject": subject,
                    "text": words,
                }
            ]
        }
    seen = observations.Observation("mail.changed", "google-1", version, version, at, context)
    return observations.receive(database, seen, at).id


def wake_up(
    database: sqlite3.Connection, thread: str, sender: str, subject: str, at: float
) -> tasks.Task:
    """A Wake-up the email started, with its card, as `events.enqueue` makes it."""
    row = change(database, thread, sender, subject, at, mine=False)
    session = uuid.uuid4().hex
    model = config.language_model().model
    sessions.create_session(database, session, source="event", model=model, now=at)
    message = sessions.add_message(
        database, session, sessions.Message("user", f"A new email: {subject}"), now=at
    )
    task = tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction=f"Look into {subject}",
        trigger="event",
        toolset="wake_up",
        owner="seed",
        now=at,
    )
    observations.admit(database, row, task.id)
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id,"
        "visible,shown_at) VALUES(?,NULL,?,?,'event',?,1,?)",
        (task.id, f"Reply on {subject}", at, row, at),
    )
    return task


def drafted(
    database: sqlite3.Connection, task: tasks.Task, name: str, to: str, subject: str, at: float
) -> str:
    draft = approvals.create_card(
        database,
        session_id=task.session_id,
        tool_call_id=f"draft-{task.id}",
        connection_id="google-1",
        account="me@example.com",
        kind="email.send",
        payload={
            "to": [to],
            "cc": [],
            "bcc": [],
            "attachments": [],
            "subject": f"Re: {subject}",
            "body": f"Hi {name.split()[0]},\n\nThanks for the note. Thursday works.\n",
        },
        summary=f"Email to {to}: Re: {subject}",
        now=at,
    )
    action_reviews.bind(database, draft.id, task)
    database.execute(
        "UPDATE tasks SET status='waiting',wait_reason='approval',owner=NULL WHERE id=?",
        (task.id,),
    )
    return draft.id


def main() -> None:
    now = time.time()
    made: dict[str, object] = {}
    with closing(db.connect()) as database, db.transaction(database):
        for minutes, (name, address, subject) in enumerate(SENDERS, start=1):
            at = now - minutes * 60
            task = wake_up(database, subject.lower().replace(" ", "-"), address, subject, at)
            made[address] = drafted(database, task, name, address, subject, at)
        at = now - 30 * 60
        found = wake_up(database, "wingtip-funding", "news@wingtip.com", "Wingtip funding", at)
        database.execute(
            "UPDATE execution_cards SET title=?,communication=?,category='answer' WHERE task_id=?",
            (
                "Wingtip raised a Series B",
                "Wingtip announced a $40M Series B this morning. Rosa Lima runs sales there.",
                found.id,
            ),
        )
        tasks.finish(database, found, "completed", now=at + 5, result="Published the card.")
        made["finding"] = found.id
        at = now - 40 * 60
        slept = change(
            database, "board-pack", "cfo@acme.com", "Board pack", at, mine=False, words=BOARD_PACK
        )
        database.execute(
            "INSERT INTO ambient_decisions(observation_id,decided_at,woke,scores_json,item_id,"
            "model) VALUES(?,?,0,'{}',NULL,'decider')",
            (slept, at),
        )
        database.execute(
            "UPDATE proactive_observations SET admitted=1,closed_reason=? WHERE id=?",
            ("Nothing worth a look.", slept),
        )
        change(database, "board-pack", "me@example.com", "Re: Board pack", now - 20 * 60, mine=True)
        made["miss"] = "board-pack"
    print(json.dumps(made))


main()
