"""The hourly tidy-up of what is in front of the user (.scratch/proactivity/spec.md), a job of
its own beside the rounds; cards past their end time leave by code apart from it, every few
minutes (`api.card_endings`). Only while a card on an Open item is on Home and proactivity is
on, one run on its own surface (`background_prompts.tidy_up`, which says what it may do), with
the sealed `tidy_up` toolset (reads, Open items and StartWakeUp), reads every such card with its
item: it merges cards about the same problem, withdraws cards whose issue is over after checking
the source, closes items whose done-when is met (their cards leave by code), and starts a Wake-up
for an item whose card is out of date, whose card replaces it (`api.round_wake_ups`,
`store.card_redos`). It never makes a card itself, notifies or decides an approval."""

import logging
import sqlite3
import uuid

from atlas import config
from atlas.harness.agent import Agent
from atlas.store import (
    card_expiry,
    execution_cards,
    open_items,
    open_items_cleanup,
    tasks,
    working_day,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

logger = logging.getLogger(__name__)

# How often the tidy-up runs.
EVERY = 3600.0
HEADING = "Tidying up Home"


class TidyUp:
    """The tidy-up tick, a step of each pass (`api.own_work`): once an hour, remembering its last
    pass, which a restarted engine reads from the last tidy-up's task, so a restart never runs it
    again early."""

    def __init__(self, agent: Agent, database: sqlite3.Connection):
        self._agent, self._database = agent, database
        self._last: float | None = None

    def tick(self, now: float) -> None:
        if self._last is None:
            self._last = _last_look(self._database)
        if now - self._last < EVERY:
            return
        self._last = now
        open_items_cleanup.report(self._database, now)
        if config.proactivity_settings().enabled:
            if open_items_cleanup.due(self._database):
                _clean_up_once(self._agent, self._database, now)
            _look(self._agent, self._database, now)


def _look(agent: Agent, database: sqlite3.Connection, now: float) -> None:
    """The model's pass over Home, when there is anything on it and no tidy-up still at work."""
    cards = on_home(database, now)
    if not cards or _at_work(database):
        return
    with transaction(database):
        if tasks.queued_count(database) >= config.execution_policy().queued_tasks:
            return
        task = agent.admit(
            uuid.uuid4().hex,
            HEADING,
            trigger="round",
            toolset="tidy_up",
            model_text=instruction(database, cards),
            surface="tidy_up",
        )
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
        )


def _clean_up_once(agent: Agent, database: sqlite3.Connection, now: float) -> None:
    """The one-time look over the Open items carried into OPEN_ITEMS.md: the tidy-up's tools
    (sources to read, nothing to change but Open items) and its own prompt."""
    with transaction(database):
        if not open_items.open_now(database):
            open_items_cleanup.started(database, None, now)
            return
        task = agent.admit(
            uuid.uuid4().hex,
            open_items_cleanup.HEADING,
            trigger="round",
            toolset="tidy_up",
            model_text=open_items_cleanup.instruction(database),
            surface="items_cleanup",
        )
        open_items_cleanup.started(database, task.id, now)
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
        )


def on_home(database: sqlite3.Connection, now: float) -> list[execution_cards.Card]:
    """The cards of Atlas's own work in front of the user now: not faded off Home at the end of
    its day or its own moment (`card_liveness.faded`), and not a brief or saved routine's run,
    which belong to no Open item."""
    day = working_day.current()
    return [
        card
        for card in execution_cards.list_cards(database)
        if card.open_item_id is not None
        and (work := tasks.find(database, card.task_id)) is not None
        and not execution_cards.faded_off_home(database, card, status=work.status, now=now, day=day)
    ]


def _last_look(database: sqlite3.Connection) -> float:
    """When the last hourly tidy-up was admitted; 0 for none."""
    row = database.execute(
        "SELECT MAX(t.created_at) FROM tasks t JOIN sessions s ON s.id=t.session_id"
        " WHERE s.surface='tidy_up'"
    ).fetchone()
    return float(row[0] or 0.0)


def _at_work(database: sqlite3.Connection) -> bool:
    return (
        database.execute(
            "SELECT 1 FROM tasks t JOIN sessions s ON s.id=t.session_id WHERE s.title=? "
            f"AND t.status IN {TASKS.sql('unfinished')} LIMIT 1",
            (HEADING,),
        ).fetchone()
        is not None
    )


def instruction(database: sqlite3.Connection, cards: list[execution_cards.Card]) -> str:
    """What the tidy-up run's message says: every card on Home with its item. What it may do is
    its prompt's."""
    return "This is the hourly tidy-up. Cards on Home now:\n" + cards_context(database, cards)


def cards_context(database: sqlite3.Connection, cards: list[execution_cards.Card]) -> str:
    """Bounded words on each card with its item's identity, completion condition and expiry."""
    lines: list[str] = []
    for card in cards:
        item = open_items.get(database, card.open_item_id) if card.open_item_id else None
        expiry = card_expiry.of(database, card.task_id)
        lines.append(
            f"- card {card.task_id}: {card.title}"
            + (f" (item {item.id}: {item.text}; done when: {item.done_when})" if item else "")
            + (f" [{expiry.kind}]" if expiry else "")
            + (f" What happened: {card.communication[:1000]}" if card.communication else "")
        )
    return "\n".join(lines)
