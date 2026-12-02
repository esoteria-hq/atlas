"""The one-time look over the Open items carried into OPEN_ITEMS.md (.scratch/proactivity/spec.md,
"The move"): one run keeps only the items that pass the opening rule and closes the rest; then one
result card lists what it closed, each still in CLOSED_ITEMS.md, where a reply on the card brings
any back. It happens once a profile."""

import json
import sqlite3
import uuid

from atlas.store import execution_cards, open_items, sessions, task_states, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

HEADING = "Open items, cleaned up"


def due(database: sqlite3.Connection) -> bool:
    """Whether the look hasn't started yet."""
    return database.execute("SELECT 1 FROM open_items_cleanup").fetchone() is None


def started(database: sqlite3.Connection, task_id: str | None, now: float) -> None:
    """The look started with `task_id`; None for a profile with nothing to look over."""
    database.execute(
        "INSERT OR IGNORE INTO open_items_cleanup(id,task_id,started_at,reported) VALUES(1,?,?,?)",
        (task_id, now, int(task_id is None)),
    )


def instruction(database: sqlite3.Connection) -> str:
    """What the run reads: the rule, and every open item as one line."""
    lines = [
        f"- {item.id}: {item.text} (done when: {item.done_when}; whose move: {item.waiting_on}; "
        f"people: {', '.join(json.loads(item.people_json)) or 'none'})"
        for item in open_items.open_now(database)
    ]
    return (
        "Go over every Open item below once, reading its block (UpdateOpenItems read with its "
        "id) and its real source where you need to:\n"
        "- Keep it only for a real promise, ask, deadline, money matter or problem in the user's "
        "work. A person alone, a single CI run of a repeating problem, or something already over "
        "isn't one: close it (UpdateOpenItems close, why done, not needed or dropped, or merged"
        " into "
        "<id> for a repeat of another item), with the reason in evidence.\n"
        "- For each one you keep, check Whose move: them whenever the ball is in someone else's "
        "court; write its block when it changes, with a Next check only for a real reason.\n"
        "- Make no card and ask nothing; the user is told what you closed.\n"
        "Open items:\n" + "\n".join(lines)
    )


def report(database: sqlite3.Connection, now: float) -> str | None:
    """Once the look finished, its one card listing what it closed (none when it closed
    nothing); the card, by task."""
    row = database.execute(
        "SELECT task_id FROM open_items_cleanup WHERE reported=0 AND task_id IS NOT NULL"
    ).fetchone()
    if row is None:
        return None
    task = tasks.find(database, row[0])
    if task is None or task.status not in TASKS.group("finished"):
        return None
    closed = database.execute(
        "SELECT DISTINCT i.text FROM open_item_history h JOIN open_items i ON i.id=h.item_id "
        "WHERE h.task_id=? AND i.status!='open' ORDER BY i.text",
        (task.id,),
    ).fetchall()
    with transaction(database):
        database.execute("UPDATE open_items_cleanup SET reported=1")
        if not closed:
            return None
        card = _card(database, now)
        execution_cards.status_card(database, card)
        listed = "\n".join(f"- {text}" for (text,) in closed)
        execution_cards.communicate(
            database,
            card,
            title=f"{len(closed)} Open item{'' if len(closed) == 1 else 's'} closed in the move",
            text=(
                "Atlas went over every Open item once as they moved to OPEN_ITEMS.md and closed "
                "the ones that weren't a real promise, ask, deadline, money matter or problem:\n"
                + listed
                + "\nThey're kept in CLOSED_ITEMS.md. Reply here to bring any back."
            ),
            category="answer",
            reason="",
            quiet=False,
        )
        execution_cards.surface(database, card, now)
    return card


def _card(database: sqlite3.Connection, now: float) -> str:
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="event", model="", now=now)
    message = sessions.add_message(database, session_id, sessions.Message("user", HEADING), now=now)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction=HEADING,
        trigger="job",
        toolset="routine",
        owner="atlas",
        now=now,
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id) "
        "VALUES(?,NULL,?,?,'event','open_items_cleanup')",
        (task.id, HEADING, now),
    )
    database.execute("INSERT INTO routine_progress(task_id) VALUES(?)", (task.id,))
    task_states.done(database, task.id, now=now)
    return task.id
