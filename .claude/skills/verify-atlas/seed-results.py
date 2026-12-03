"""Seed a verify-atlas run with three Results (actions that went without a card), so Home's
Today's output can show its Did rows without a model key: three emails sent with nobody deciding
their card, each with the receipt saying what let it go: one by an Allow automatically rule, one
by Auto Review, one the user asked for. Each is recorded the way the engine records it (a task,
its card sent through the store, its `requested_actions` row); nothing else is touched.

Usage, from the repo root (then `$V reload`):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-results.py

`--more <n>` adds n emails the user asked for, to bulk<i>@example.com, half a second apart and
newer than the three: a month longer than What Atlas did's first page (50 rows).

It prints the cards' ids, newest first.
"""

import argparse
import json
import os
import sys
import time
import uuid
from contextlib import closing
from pathlib import Path

from atlas import config
from atlas.store import approvals, auto_review_rules, db, requested_actions, sessions, tasks

# Writes test data, so only into the profile ATLAS_HOME names: never the developer's own
# ~/.atlas, where atlas.paths falls back when ATLAS_HOME is unset (it once seeded 19 cards there).
_HOME = os.environ.get("ATLAS_HOME", "").strip()
if not _HOME or Path(_HOME).expanduser().resolve() == (Path.home() / ".atlas").resolve():
    sys.exit("Set ATLAS_HOME to a run's profile (.verify/<run>/home); this never writes ~/.atlas.")

ACCOUNT = "dana@example.com"
RULE = "Don't ask me before emailing Dana Whitfield at Acme."
SENDS = [
    ("rule", "dana.whitfield@acme.com", "Acme pilot: Thursday agenda", "The agenda."),
    ("auto_review", "marcus@globex.com", "Globex renewal: notice window", "It opens Monday."),
    ("asked", "priya@acme.com", "Security review notes", "The notes from today's review."),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--more", type=int, default=0)
    more = parser.parse_args().more
    now = time.time()
    bulk = [
        (now - 1 - n * 0.5, "asked", f"bulk{n}@example.com", f"Bulk note {n}", "A note.")
        for n in range(more)
    ]
    made = []
    with closing(db.connect()) as database, db.transaction(database):
        auto_review_rules.add_rule(database, RULE, "allow_automatically", "settings", now=now)
        sends = [(now - minutes * 300, *send) for minutes, send in enumerate(SENDS, start=1)]
        for call, (at, by, to, subject, body) in enumerate([*bulk, *sends], start=1):
            summary = f"Email to {to}: {subject}"
            session = uuid.uuid4().hex
            sessions.create_session(
                database, session, source="event", model=config.language_model().model, now=at
            )
            message = sessions.add_message(
                database, session, sessions.Message("user", summary), now=at
            )
            task = tasks.begin(
                database,
                session_id=session,
                message_id=message,
                instruction=summary,
                trigger="event",
                toolset="proactive",
                owner="seed",
                now=at,
            )
            card = approvals.create_card(
                database,
                session_id=session,
                tool_call_id=f"seeded-result-{call}",
                connection_id="nowhere",
                account=ACCOUNT,
                kind="email.send",
                payload={
                    "to": [to],
                    "cc": [],
                    "bcc": [],
                    "attachments": [],
                    "subject": subject,
                    "body": f"Hi,\n\n{body}\n\nRowan",
                },
                summary=summary,
                now=at,
            )
            allowed = requested_actions.Allowed(by, RULE if by == "rule" else None)  # type: ignore[arg-type]
            requested_actions.record(database, card.id, task.id, allowed)
            approvals.start_sending(database, card.id, card.payload, now=at + 2, by=None)
            approvals.finish(database, card.id, "sent", result_id=f"seeded-{call}")
            tasks.finish(database, task, "completed", now=at + 5, result="Sent.")
            made.append(card.id)
    print(json.dumps({"results": made}))


main()
