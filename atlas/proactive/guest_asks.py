"""Atlas asks an invited guest how their free week is going: on day 2 what they tried and what was
confusing, on day 6 whether they would pay to keep Atlas and why not
(docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md).

Each ask is a hidden turn of Atlas's own (Grok Bot's hidden wake, `api.chat_wakes.own_turn`) in a
chat Atlas starts for the week, "Your free week", so Atlas speaks through SendToUser as in any
turn, and the guest's first reply there is their answer (`guest_feedback.said`). Each day is asked
once, within its own days of the week, while the chat has no turn going; a guest who paid, or a
user the builder never marked a guest, is never asked.
"""

import logging
import sqlite3
import uuid
from typing import Protocol

from atlas import config
from atlas.harness.agent import Agent
from atlas.store import guest_feedback, sessions, tasks
from atlas.store.db import transaction
from atlas.store.guest_feedback import DAY, Ask, AskDay

logger = logging.getLogger(__name__)

CHAT_TITLE = "Your free week"
# Each ask's days of the week, counted from its start: day 2 until day 5 begins, so it never lands
# just before day 6's, then day 6 until the week ends.
_WINDOWS: dict[AskDay, tuple[float, float]] = {2: (1 * DAY, 4 * DAY), 6: (5 * DAY, 7 * DAY)}
# What each ask asks for in its note; the scripted models know each ask by these words.
ASKING: dict[AskDay, str] = {
    2: (
        "The people who make Atlas want to hear how it's going: in one short, friendly message,"
        " ask what they have tried so far and what was confusing"
    ),
    6: (
        "In one short, friendly message, ask whether they would pay to keep Atlas, and if not, why"
        " not"
    ),
}


class OwnTurn(Protocol):
    """A hidden turn of Atlas's own in a chat, ready for pickup (`api.chat_wakes.own_turn`), in
    the caller's transaction."""

    def __call__(
        self, agent: Agent, database: sqlite3.Connection, session_id: str, told: str, *, now: float
    ) -> tasks.Task: ...


def ask_due(agent: Agent, database: sqlite3.Connection, now: float, *, own_turn: OwnTurn) -> None:
    """Make the ask whose days hold `now`, if it isn't made yet and its chat is quiet."""
    week = guest_feedback.week(database)
    if week is None or week.paid_at is not None:
        return
    day: AskDay | None = next(
        (
            each
            for each, (opens, closes) in _WINDOWS.items()
            if week.started_at + opens <= now < week.started_at + closes
        ),
        None,
    )
    if day is None:
        return
    today = int((now - week.started_at) // DAY) + 1
    try:
        with transaction(database):
            made = guest_feedback.asks(database)
            if day in made:
                return
            session_id = _the_weeks_chat(database, made)
            if session_id is not None and _going(database, session_id):
                return
            if session_id is None:
                session_id = _started(database, now)
            if guest_feedback.asked(database, day, session_id, now=now):
                own_turn(agent, database, session_id, _told(day, today), now=now)
    except Exception:  # tried again at the next pass
        logger.exception("asking the guest on day %s failed", day)


def _told(day: AskDay, today: int) -> str:
    left = 7 - today
    ends = "ends today" if left <= 0 else "ends tomorrow" if left == 1 else f"ends in {left} days"
    return (
        f"[Atlas note, not from the user] It is day {today} of the user's free week of Atlas,"
        f" which {ends}. {ASKING[day]}, and say their answer goes straight to the team that makes"
        " Atlas. Ask nothing else, offer nothing else, and end the turn."
    )


def _the_weeks_chat(database: sqlite3.Connection, made: dict[AskDay, Ask]) -> str | None:
    """The chat an earlier ask was made in, while it is still there."""
    for ask in made.values():
        if ask.session_id is not None and sessions.find_session(database, ask.session_id):
            return ask.session_id
    return None


def _going(database: sqlite3.Connection, session_id: str) -> bool:
    latest = tasks.latest_top_level(database, session_id)
    return latest is not None and not tasks.terminal(latest)


def _started(database: sqlite3.Connection, now: float) -> str:
    session_id = uuid.uuid4().hex
    model = config.language_model().model
    sessions.create_session(database, session_id, source="chat", model=model, now=now)
    # Not `derived`, which the titler replaces from the chat's words: Atlas names this chat
    # itself, kept as a name already given; the guest can still rename it.
    sessions.set_title(database, session_id, CHAT_TITLE, source="llm")
    return session_id
