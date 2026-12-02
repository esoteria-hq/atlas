"""Seed a verify-atlas run with a miss two days old (features/proactivity.md, Misses into the
noise eval): an email from Acme's CFO the Decision model left asleep two days ago, which the user
answered themselves 30 hours later, and beside it an email of the same age that went no further
than handled (no verdict asleep), each with its words as a notice keeps them. Both are recorded as
the engine records them (`observations.receive`, the Decision model's verdict as
`ambient_decision` keeps it, `observations.cancel`), then the store's upkeep runs once
(`observations.forget_context`, as the engine runs it every five minutes), so `atlas trace
misses` reads what the store kept.

Usage, from the repo root (in the Linux container, `infra/verify-linux/verify exec uv run python
…`):

    ATLAS_HOME=.verify/<run>/home uv run python .claude/skills/verify-atlas/seed-old-miss.py

It prints both changes' rows and whether each still keeps its words."""

import json
import os
import sys
import time
import uuid
from contextlib import closing

from atlas.store import db, observations

# Writes test data, so only into the profile ATLAS_HOME names, never the developer's own ~/.atlas.
if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home (.verify/<run>/home).")

HOUR = 3600.0
ASKED = (
    "Hi, the board meets Friday. Can you send me the Q4 pipeline numbers for the board pack by"
    " Thursday noon?"
)
HANDLED = "Thanks for the call yesterday, nothing needed from you."


def email(thread: str, sender: str, words: str, at: float, *, mine: bool = False) -> str:
    version = uuid.uuid4().hex
    context: dict[str, object] = {
        "message": {"thread_id": thread, "subject": "Board pack", "sender": {"address": sender}},
        "from_user": mine,
        "current_thread": {
            "messages": [
                {
                    "message_id": version,
                    "sender": sender,
                    "to": "me@example.com",
                    "subject": "Board pack",
                    "text": words,
                }
            ]
        },
    }
    seen = observations.Observation("mail.changed", "google-1", version, version, at, context)
    with closing(db.connect()) as database:
        row = observations.receive(database, seen, at).id
        if thread == "old-board-pack" and not mine:
            with db.transaction(database):
                database.execute(
                    "INSERT INTO ambient_decisions(observation_id,decided_at,woke,scores_json,"
                    "item_id,model) VALUES(?,?,0,'{}',NULL,'decider')",
                    (row, at),
                )
        observations.cancel(database, seen, why="Nothing worth a look.")
    return row


def main() -> None:
    now = time.time()
    at = now - 48 * HOUR
    asleep = email("old-board-pack", "cfo@acme.com", ASKED, at)
    handled = email("old-call-notes", "ops@acme.com", HANDLED, at)
    email("old-board-pack", "me@example.com", "Sending them Thursday.", at + 30 * HOUR, mine=True)
    with closing(db.connect()) as database:
        observations.forget_context(database, now)
        kept = dict(
            database.execute(
                "SELECT id,context_kept FROM proactive_observations WHERE id IN (?,?)",
                (asleep, handled),
            ).fetchall()
        )
    print(json.dumps({"asleep": [asleep, kept[asleep]], "handled": [handled, kept[handled]]}))


main()
