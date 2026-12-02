"""Seed a live verify-atlas run with the older history a lesson needs (features/proactivity-live.md,
The lessons loop): the live fixture has no clock, and a "bring less" lesson rests on seen cards
from three threads on three days. Five podcast hosts' invitations to the user to come on as a
guest, one a day from six days ago to two days ago, each on its own thread and each a Wake-up of
Atlas's own work holding the reply it drafted: three the user saw an hour after they came and left
waiting, two they dismissed with "Not useful". Beside them, three buyers' emails on three days whose
drafted replies the user sent as written. Each is recorded the way the engine records it
(`observations.receive` and `admit`, the Wake-up's card as `proactive.events.enqueue` inserts it,
`approvals.create_card`, `action_reviews.bind`, `card_seen.mark`, `approvals.dismiss` with
`card_dismissals.record` and `give_reason`, `approvals.start_sending` and `finish`), all in one
transaction, and no task is left for the engine to run. No model and no account: nothing is sent.

Usage, from the repo root, on the Mac (the live fixture runs there):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-podcast-lessons.py

It prints each card id by its thread and fate."""

import json
import os
import sqlite3
import sys
import time
import uuid
from contextlib import closing

from atlas import config
from atlas.store import (
    action_reviews,
    approvals,
    card_dismissals,
    card_seen,
    db,
    observations,
    sessions,
    tasks,
)

# Writes test data, so only into the profile ATLAS_HOME names, never the developer's own ~/.atlas.
if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home (.verify/<run>/home).")

DAY = 24 * 3600.0
HOUR = 3600.0

# (days ago, host, address, show, what the user did)
PODCASTS = [
    (6, "Gus Romero", "gus@pitchperfect.fm", "Pitch Perfect", "left"),
    (5, "Leah Brandt", "leah@smallbizsales.show", "Small Biz Sales", "not useful"),
    (4, "Rohan Mehta", "rohan@cadencecast.io", "Cadence Cast", "left"),
    (3, "Tess Duval", "tess@winrateweekly.fm", "Win Rate Weekly", "not useful"),
    (2, "Marta Lindqvist", "marta@talktrackpod.com", "Talk Track", "left"),
]
# (days ago, name, address, subject): buyers whose reply the user sent as written.
BUYERS = [
    (5, "Priya Shah", "priya@acme.com", "Acme pilot pricing question"),
    (3, "Sam Lee", "sam@contoso.com", "Contoso security review timeline"),
    (1, "Elena Ruiz", "elena@fabrikam.com", "Fabrikam rollout start date"),
]


def wake_up(
    database: sqlite3.Connection,
    thread: str,
    sender: str,
    subject: str,
    heading: str,
    at: float,
) -> tasks.Task:
    """The email on its thread and the Wake-up it started, with its card, as `events.enqueue`
    makes it."""
    version = uuid.uuid4().hex
    change = observations.Observation(
        "mail.changed",
        "google-1",
        version,
        version,
        at,
        {
            "message": {"thread_id": thread, "subject": subject, "sender": {"address": sender}},
            "from_user": False,
        },
    )
    row = observations.receive(database, change, at).id
    session = uuid.uuid4().hex
    sessions.create_session(
        database, session, source="event", model=config.language_model().model, now=at
    )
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
        (task.id, heading, at, row, at),
    )
    return task


def drafted(
    database: sqlite3.Connection, task: tasks.Task, to: str, subject: str, body: str, at: float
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
            "body": body,
        },
        summary=f"Email to {to}: Re: {subject}",
        now=at,
    )
    action_reviews.bind(database, draft.id, task)
    return draft.id


def podcast(
    database: sqlite3.Connection, n: int, host: str, address: str, show: str, did: str, at: float
) -> str:
    subject = f"Guest invite: {show} podcast"
    task = wake_up(
        database,
        f"podcast-old-{n}",
        address,
        subject,
        f"Reply to {host.split()[0]} with times to record {show}",
        at,
    )
    card = drafted(
        database,
        task,
        address,
        subject,
        f"Hi {host.split()[0]},\n\nThanks for thinking of me. Tuesday or Thursday afternoon next "
        "week works to record.\n",
        at,
    )
    card_seen.mark(database, [(card, "approval")], now=at + HOUR)
    if did == "left":
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason='approval',owner=NULL WHERE id=?",
            (task.id,),
        )
        return card
    decided = at + 2 * HOUR
    approvals.dismiss(database, card, now=decided, by="pressed")
    card_dismissals.record(database, card, "approval", f"Email to {address}", now=decided)
    card_dismissals.give_reason(database, card, "not_useful")
    tasks.finish(database, task, "completed", now=decided, result="The user dismissed the draft.")
    return card


def buyer(
    database: sqlite3.Connection, n: int, name: str, address: str, subject: str, at: float
) -> str:
    task = wake_up(database, f"buyer-old-{n}", address, subject, f"Reply to {name.split()[0]}", at)
    body = f"Hi {name.split()[0]},\n\nThanks, here is the answer you asked for.\n"
    card = drafted(database, task, address, subject, body, at)
    card_seen.mark(database, [(card, "approval")], now=at + 600)
    sent = at + 900
    payload = {
        "to": [address],
        "cc": [],
        "bcc": [],
        "attachments": [],
        "subject": f"Re: {subject}",
        "body": body,
    }
    approvals.start_sending(database, card, payload, now=sent, by="pressed")
    approvals.finish(database, card, "sent", result_id=f"sent-{n}")
    tasks.finish(database, task, "completed", now=sent + 5, result="The user sent the reply.")
    return card


def main() -> None:
    now = time.time()
    made: dict[str, str] = {}
    with closing(db.connect()) as database, db.transaction(database):
        for n, (days, host, address, show, did) in enumerate(PODCASTS, start=1):
            made[f"podcast-old-{n} ({did})"] = podcast(
                database, n, host, address, show, did, now - days * DAY
            )
        for n, (days, name, address, subject) in enumerate(BUYERS, start=1):
            made[f"buyer-old-{n} (sent)"] = buyer(
                database, n, name, address, subject, now - days * DAY
            )
    print(json.dumps(made, indent=1))


main()
