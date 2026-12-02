"""The Lessons offer cards made so far (`lessons.offer`, `approvals.lesson_offers`), read back from
`approvals` itself: what each offered and what became of it (`made`), which the Lessons review
holds a new offer to (`store.lesson_offers`), and which waiting ones reached their end time
(`past_end`). Nothing else keeps them, so a Dismiss, a Bring back or an expiry needs no second
record kept in step."""

import sqlite3
from typing import cast

from atlas.store import card_seen, working_day
from atlas.store.lesson_offers import Before, OfferKind, OfferState


def made(database: sqlite3.Connection) -> list[Before]:
    """Every offer made, oldest first: waiting while its card waits (set aside with Not now
    included), answered once the user pressed either key, and ended seen or unseen once its end
    time took it with nobody answering."""
    rows = database.execute(
        "SELECT id, json_extract(payload, '$.offer'), json_extract(payload, '$.subject'),"
        " created_at, status, decided_by FROM approvals WHERE kind = 'lessons.offer'"
        " ORDER BY created_at, rowid"
    ).fetchall()
    seen = card_seen.first_seen(database, [(str(row[0]), "approval") for row in rows])
    found: list[Before] = []
    for card_id, kind, subject, created_at, status, decided_by in rows:
        state: OfferState
        if status == "pending":
            state = "waiting"
        elif status != "dismissed" or decided_by is not None:
            state = "answered"
        else:
            state = "ended seen" if (str(card_id), "approval") in seen else "ended unseen"
        found.append(Before(cast(OfferKind, kind), str(subject), float(created_at), state))
    return found


def past_end(database: sqlite3.Connection, now: float) -> list[tuple[str, float]]:
    """The offers still waiting past the end of the user's working day they came in, as every card
    Atlas brings on its own ends (docs/adr/2026-11-05-every-card-atlas-brings-ends-on-time.md),
    each with how long it waited; one set aside with Not now waits for its morning."""
    day = working_day.current()
    rows = database.execute(
        "SELECT id, created_at FROM approvals WHERE kind = 'lessons.offer' AND status = 'pending'"
        " AND id NOT IN (SELECT card_id FROM approval_attention)"
    ).fetchall()
    return [
        (str(card_id), now - float(created_at))
        for card_id, created_at in rows
        if day.end_after(float(created_at)) <= now
    ]
