"""Seed for the acted-on number (PR #475 review, bug 6): three Wake-ups of Atlas's own work this
hour. Priya's draft was seen on Needs you and sent; the Wingtip Finding was seen on Home and the
user opened a discussion of it; Sam's draft was sent without ever being on screen (as a Comeback's
card, decided in a chat). Recorded as the engine records each (observations.receive and admit,
the Wake-up's card, approvals.create_card, card_seen.mark, approvals.start_sending and finish).

    infra/verify-linux/verify exec uv run python .claude/skills/verify-atlas/seed-acted-on.py
"""

import json
import os
import sys
import time
import uuid
from contextlib import closing

from atlas import config
from atlas.store import (
    action_reviews,
    approvals,
    card_seen,
    db,
    observations,
    sessions,
    tasks,
)

if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home.")


def wake_up(database, thread: str, sender: str, subject: str, at: float) -> tasks.Task:
    version = uuid.uuid4().hex
    context = {"message": {"thread_id": thread, "subject": subject, "sender": {"address": sender}}}
    seen = observations.Observation("mail.changed", "google-1", version, version, at, context)
    row = observations.receive(database, seen, at).id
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
        (task.id, f"Reply on {subject}", at, row, at),
    )
    return task


def sent_draft(database, task: tasks.Task, to: str, subject: str, at: float) -> str:
    payload = {
        "to": [to],
        "cc": [],
        "bcc": [],
        "attachments": [],
        "subject": f"Re: {subject}",
        "body": "Thanks, Thursday works.\n",
    }
    card = approvals.create_card(
        database,
        session_id=task.session_id,
        tool_call_id=f"draft-{task.id}",
        connection_id="google-1",
        account="me@example.com",
        kind="email.send",
        payload=payload,
        summary=f"Email to {to}: Re: {subject}",
        now=at,
    )
    action_reviews.bind(database, card.id, task)
    approvals.start_sending(database, card.id, payload, now=at + 120, by="pressed")
    approvals.finish(database, card.id, "sent", result_id=f"sent-{card.id}")
    tasks.finish(database, task, "completed", now=at + 130, result="Sent.")
    return card.id


def main() -> None:
    now = time.time()
    with closing(db.connect()) as database, db.transaction(database):
        priya = wake_up(database, "acme-pricing", "priya@acme.com", "Acme pilot pricing", now - 600)
        seen_and_sent = sent_draft(
            database, priya, "priya@acme.com", "Acme pilot pricing", now - 600
        )
        card_seen.mark(database, [(seen_and_sent, "approval")], now=now - 540)

        wingtip = wake_up(database, "wingtip-funding", "news@wingtip.com", "Wingtip", now - 500)
        database.execute(
            "UPDATE execution_cards SET title=?,communication=?,category='answer',"
            "discussion_session_id=? WHERE task_id=?",
            (
                "Wingtip raised a Series B",
                "Wingtip announced a $40M Series B this morning.",
                uuid.uuid4().hex,
                wingtip.id,
            ),
        )
        tasks.finish(database, wingtip, "completed", now=now - 495, result="Published the card.")
        card_seen.mark(database, [(wingtip.id, "atlas")], now=now - 480)

        sam = wake_up(database, "globex-renewal", "sam@globex.com", "Globex renewal", now - 400)
        never_seen = sent_draft(database, sam, "sam@globex.com", "Globex renewal", now - 400)
    print(
        json.dumps(
            {"seen_and_sent": seen_and_sent, "discussed": wingtip.id, "unseen_sent": never_seen}
        )
    )


main()
