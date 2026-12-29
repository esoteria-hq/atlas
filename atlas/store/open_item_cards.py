"""An Open item's live cards as the work that reads the item sees them (its id, heading, what it
asks the user and where it stands)."""

import sqlite3

from atlas.store import (
    approvals,
    card_liveness,
    execution_cards,
    open_item_sources,
    open_items_file,
)
from atlas.store.lifecycles import TASKS

_ASKS_CHARS = 300


def live(database: sqlite3.Connection, item_id: str, *, now: float) -> list[dict[str, object]]:
    """The item's cards in front of the user at `now`, newest first."""
    return [
        _view(database, card) for card in execution_cards.live_cards(database, item_id, now=now)
    ]


def line(database: sqlite3.Connection, item_id: str, *, now: float) -> str:
    """The item's live cards in one line of a run's first message; "" when it has none."""
    cards = live(database, item_id, now=now)
    if not cards:
        return ""
    listed = "; ".join(
        f"card {card['id']} “{card['title']}”, asking: {card['asks']} ({card['state']})"
        for card in cards
    )
    return f"Its live cards, in front of the user now: {listed}"


def asks(database: sqlite3.Connection, card: execution_cards.Card) -> str:
    """What the card asks the user: its pending reviews' summaries, then its move or its words;
    its title when it says nothing more."""
    reviews = [
        found
        for review in execution_cards.reviews(database, card.task_id)
        if (found := approvals.find_card(database, review)) and found.status == "pending"
    ]
    said = card.your_move or " ".join((card.communication or "").split())
    parts = [*(review.summary for review in reviews), said[:_ASKS_CHARS]]
    return "; ".join(part for part in parts if part) or card.title


def _view(database: sqlite3.Connection, card: execution_cards.Card) -> dict[str, object]:
    work = execution_cards.family(database, card.task_id)
    if execution_cards.waits_on_rep(database, card.task_id):
        state = "waiting on the user"
    elif any(status in TASKS.group("going") for _, status, _ in work):
        state = "Atlas is working on it"
    else:
        state = "nothing of its work waits"
    return {
        "id": card.task_id,
        "title": card.title,
        "asks": asks(database, card),
        "state": state,
    }


def leave_with(database: sqlite3.Connection, item_id: str, closer: str, now: float) -> list[str]:
    """Withdraw the closed item's outstanding cards except the closer's (`closer`, a task id or
    ""); a done item keeps its cards that only report
    (docs/adr/2026-11-07-a-done-items-result-card-stays.md). Returns the stopped tasks, whose
    helpers, reviews and holds the caller lets go. An item merged into an open item hands its cards
    on instead, stopping nothing
    (docs/adr/2026-11-14-an-open-item-owns-its-works-card-from-the-first-write.md)."""
    from atlas.store import execution_attention

    row = database.execute(
        "SELECT status,inactive_reason FROM open_items WHERE id=?", (item_id,)
    ).fetchone()
    if row is None or row[0] == "open":
        return []
    own = execution_cards.owning_card(database, closer) if closer else None
    if (into := open_items_file.merged_into(row[0], row[1])) and _open(database, into, item_id):
        _merge_records(database, item_id, into, now)
        database.execute(
            "UPDATE execution_cards SET open_item_id=? WHERE open_item_id=? AND (task_id=? OR "
            f"task_id IN (SELECT c.task_id FROM execution_cards c {card_liveness.JOIN} "
            f"WHERE {card_liveness.where('outstanding')}))",
            (into, item_id, own or ""),
        )
        return []
    reason = f"Its Open item closed: {open_items_file.closed_why(row[0], row[1])}."
    stopped: list[str] = []
    for (card,) in database.execute(
        f"SELECT c.task_id FROM execution_cards c {card_liveness.JOIN} WHERE c.open_item_id=? "
        f"AND {card_liveness.where('outstanding')} "
        "AND c.task_id!=?",
        (item_id, own or ""),
    ).fetchall():
        if row[0] == "fulfilled" and _only_reports(database, card):
            continue
        stopped += execution_attention.withdraw(database, card, now, reason) or []
    return stopped


def _merge_records(
    database: sqlite3.Connection, source_id: str, target_id: str, now: float
) -> None:
    import json

    rows = database.execute(
        "SELECT id,sources_json FROM open_items WHERE id IN (?,?)", (source_id, target_id)
    ).fetchall()
    by_id = {str(row[0]): str(row[1] or "[]") for row in rows}
    combined = open_item_sources.normalize(
        [*json.loads(by_id.get(target_id, "[]")), *json.loads(by_id.get(source_id, "[]"))]
    )
    if json.dumps(combined) != by_id.get(target_id, "[]"):
        database.execute(
            "UPDATE open_items SET sources_json=?,updated_at=? WHERE id=?",
            (json.dumps(combined), now, target_id),
        )
    database.execute(
        "INSERT OR IGNORE INTO open_item_routines(item_id,routine_id,created_at) "
        "SELECT ?,routine_id,created_at FROM open_item_routines "
        "WHERE item_id=? AND stopped_at IS NULL",
        (target_id, source_id),
    )
    database.execute(
        "DELETE FROM open_item_routines WHERE item_id=? AND stopped_at IS NULL", (source_id,)
    )
    database.execute(
        "INSERT OR IGNORE INTO open_item_notes"
        "(item_id,kind,key,at,line,answer,not_responded,unanswered_at,card_kind) "
        "SELECT ?,kind,key,at,line,answer,not_responded,unanswered_at,card_kind "
        "FROM open_item_notes WHERE item_id=?",
        (target_id, source_id),
    )
    _merge_steps(database, source_id, target_id)
    database.execute(
        "UPDATE open_item_attempts SET item_id=? WHERE item_id=?", (target_id, source_id)
    )


def _merge_steps(database: sqlite3.Connection, source_id: str, target_id: str) -> None:
    target_rows = database.execute(
        "SELECT step_id,title FROM open_item_steps WHERE item_id=?", (target_id,)
    ).fetchall()
    used_ids = {str(row[0]) for row in target_rows}
    existing = {str(row[1]).lower() for row in target_rows}
    pos_row = database.execute(
        "SELECT COALESCE(MAX(position), -1) FROM open_item_steps WHERE item_id=?", (target_id,)
    ).fetchone()
    pos = int(pos_row[0]) + 1 if pos_row else 0
    for step_id, title, status, note, updated_at in database.execute(
        "SELECT step_id,title,status,note,updated_at FROM open_item_steps "
        "WHERE item_id=? ORDER BY position,step_id",
        (source_id,),
    ).fetchall():
        lowered = str(title).lower()
        if lowered in existing:
            continue
        new_id = str(step_id)
        candidate = pos + 1
        while new_id in used_ids:
            new_id = f"step-{candidate}"
            candidate += 1
        used_ids.add(new_id)
        existing.add(lowered)
        database.execute(
            "INSERT OR IGNORE INTO open_item_steps"
            "(item_id,step_id,position,title,status,note,updated_at) VALUES(?,?,?,?,?,?,?)",
            (target_id, new_id, pos, title, status, note, updated_at),
        )
        pos += 1


def _open(database: sqlite3.Connection, item_id: str, besides: str) -> bool:
    found = database.execute(
        "SELECT 1 FROM open_items WHERE id=? AND id!=? AND status='open'", (item_id, besides)
    )
    return found.fetchone() is not None


def _only_reports(database: sqlite3.Connection, card: str) -> bool:
    from atlas.store import card_expiry

    expiry = card_expiry.of(database, card)
    return (
        expiry is not None
        and expiry.kind == "result"
        and not execution_cards.waits_on_rep(database, card)
    )
