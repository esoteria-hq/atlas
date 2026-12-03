"""A routine's run that never happened (its catch-up window passed, or too much other work was
waiting) reaches the rep as one result card for the routine, saying which run and why: a later
one replaces its words, never stacks a second card, and, being a result, never notifies
(`.scratch/card-system/spec.md` decisions 1 and 12). A run skipped because the routine's previous
one is still going or stuck leaves nothing: that run's own card is in front of the rep."""

import sqlite3
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from atlas.store import execution_cards, sessions, task_states, tasks
from atlas.store.db import transaction
from atlas.store.routines import Routine

# Why a run didn't happen, in the card's words.
LATE = "Atlas wasn't running in time to start it"
ASLEEP = "the computer Atlas runs on was asleep"
FULL = "too much other work was waiting"


def tell(database: sqlite3.Connection, routine: Routine, slot: float, why: str, now: float) -> str:
    """The routine's missed-run card says the run at `slot` didn't happen and `why`, back on Home
    (one the rep dismissed or set aside included). Returns the card's id."""
    when = datetime.fromtimestamp(slot, ZoneInfo(routine.timezone))
    title = f"{routine.name} didn't run"
    at = f"{when.hour % 12 or 12}:{when:%M} {'am' if when.hour < 12 else 'pm'}"
    words = (
        f"Your {routine.name} routine didn't run on {when:%A} at {at}: {why}."
        " It runs again at its next time."
    )
    with transaction(database):
        found = database.execute(
            "SELECT task_id FROM execution_cards WHERE routine_id=? AND origin_kind='routine' "
            "AND origin_id=?",
            (routine.id, _origin(routine)),
        ).fetchone()
        card_id = str(found[0]) if found else _card(database, routine, title, now)
        execution_cards.status_card(database, card_id)
        execution_cards.communicate(
            database, card_id, title=title, text=words, category="answer", reason="", quiet=False
        )
        database.execute(
            "UPDATE execution_attention SET until_at=NULL,declined=0 WHERE task_id=?", (card_id,)
        )
        database.execute("UPDATE execution_cards SET visible=0 WHERE task_id=?", (card_id,))
        execution_cards.surface(database, card_id, now)
    return card_id


def _origin(routine: Routine) -> str:
    return "missed:" + routine.id


def _card(database: sqlite3.Connection, routine: Routine, title: str, now: float) -> str:
    session_id = uuid.uuid4().hex
    sessions.create_session(database, session_id, source="event", model="", now=now)
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", title), now=now
    )
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=title,
        trigger="job",
        toolset="routine",
        owner="atlas",
        now=now,
    )
    database.execute(
        "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,origin_id) "
        "VALUES(?,?,?,?,'routine',?)",
        (task.id, routine.id, title, now, _origin(routine)),
    )
    database.execute("INSERT INTO routine_progress(task_id) VALUES(?)", (task.id,))
    task_states.done(database, task.id, now=now)
    return task.id
