"""Seed for a failed yes on an Open item (PR #475 review, bug 5): the Open item the customer's
pilot-thread is about, which `fixture own-reply`'s Wake-up didn't write itself, with that work's
card on it, as a Wake-up that kept its item before drafting would leave it. Run after
`fixture own-reply` (or `fixture own-invite`, whose invite card it takes instead) and `fixture
settle`; prints the item and the waiting card.

    infra/verify-linux/verify exec uv run python .claude/skills/verify-atlas/seed-failed-yes-item.py
"""

import json
import os
import sys
import time
from contextlib import closing

from atlas.store import action_reviews, approvals, db, execution_cards, open_items

if not os.environ.get("ATLAS_HOME", "").strip():
    sys.exit("Set ATLAS_HOME to the run's home.")

now = time.time()
with closing(db.connect()) as database:
    [draft] = [
        card
        for card in approvals.waiting_cards(database)
        if card.kind in ("email.send", "calendar.change")
        and "customer@example.test"
        in [*card.payload.get("to", []), *card.payload.get("attendees", [])]
    ]
    task = action_reviews.task_for(database, draft.id)
    assert task is not None
    owner = execution_cards.owning_card(database, task.id, discussions=False)
    assert owner is not None and execution_cards.atlas_initiated(database, owner)
    item = open_items.add(
        database,
        {
            "goal_key": "verification-pilot-reply",
            "text": "Get the customer the 12-seat pilot proposal",
            "done_when": "The customer has the proposal",
            "waiting_on": "user",
            "check_at": None,
            "source_refs": [
                {
                    "source": "mail.thread",
                    "connection_id": draft.connection_id,
                    "resource": "pilot-thread",
                }
            ],
        },
        evidence="The customer is waiting on a reply about the pilot proposal.",
        task_id="",
        now=now,
    )
    database.execute("UPDATE execution_cards SET open_item_id=? WHERE task_id=?", (item.id, owner))
    database.commit()
print(json.dumps({"item": item.id, "draft": draft.id, "work": owner}))
