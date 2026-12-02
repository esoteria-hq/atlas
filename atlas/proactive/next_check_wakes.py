"""Each pass starts the work of every Open item whose Next check has come
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md), as one Wake-up inbox row (source
`atlas.check`, one per item and check time), wherever it goes (`comebacks.destination`): an item
the user's chat opened comes back to that chat once it is quiet, the row admitted to a hidden
turn of Atlas's own there (a Comeback,
docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md), and is held, writing
nothing, while that chat's turn is unfinished or proactivity is off; any other item's row is
admitted through `event_dispatch.enqueue` like any other, its card a check's that goes straight to
the user, the longest overdue first and a few at a time (`next_checks.room`, which Comebacks don't
use). A Next check that came while the engine was off starts at the first pass after; one whose
item other work is at work on is admitted and waits at pickup (`open_item_runs`); while
proactivity is off a Wake-up waits at pickup as every Wake-up does."""

import logging
import sqlite3
from typing import Protocol

from atlas import config
from atlas.harness import comeback_news
from atlas.harness.agent import Agent
from atlas.proactive import event_dispatch
from atlas.store import comebacks, next_checks, observations, open_items, review_sources, tasks
from atlas.store.comebacks import Comeback, Hold, WakeUp
from atlas.store.db import transaction
from atlas.store.observations import Observation
from atlas.store.proactive_lifecycles import WAKE_UPS

logger = logging.getLogger(__name__)


class OwnTurn(Protocol):
    """A hidden turn of Atlas's own in a chat, ready for pickup (`api.chat_wakes.own_turn`), in
    the caller's transaction."""

    def __call__(
        self, agent: Agent, database: sqlite3.Connection, session_id: str, told: str, *, now: float
    ) -> tasks.Task: ...


def start_due(agent: Agent, database: sqlite3.Connection, now: float, *, own_turn: OwnTurn) -> None:
    """Stop checking items whose goal's end date passed, then start the work of each due Next
    check not started yet: a Comeback in its quiet chat, or a Wake-up while there is room; the
    rest stay due for a later pass, as does every Wake-up once the task queue is full. An item
    whose work can't be written, for whatever reason, is logged and passed over, so one bad item
    never holds back the others."""
    next_checks.end_passed(database, now)
    room = next_checks.room(database)
    for item in next_checks.due(database, now):
        try:
            found = next_checks.observation(item, now)
            if _started(database, found.version):
                continue
            match comebacks.destination(database, item):
                case Hold():
                    continue
                case Comeback(session_id=session_id):
                    _come_back(agent, database, item, found, session_id, own_turn, now)
                    continue
                case WakeUp():
                    if room <= 0:
                        continue
            with transaction(database):
                if event_dispatch.enqueue(agent, database, found, now) is None:
                    room = 0
                    continue
        except Exception:
            logger.exception("Open item %s's Next check can't start", item.id)
            continue
        room -= 1


def _come_back(
    agent: Agent,
    database: sqlite3.Connection,
    item: open_items.Item,
    found: Observation,
    session_id: str,
    own_turn: OwnTurn,
    now: float,
) -> None:
    """The firing's row admitted to a hidden turn of Atlas's own in the chat, both or neither;
    nothing while proactivity is off, so no hidden turn waits in the user's chat. The row is no
    origin of the turn's cards: the item's next check firing is a timer, not a change to what a
    card of the turn was prepared from, so it never makes that card stale."""
    if not config.proactivity_settings().enabled:
        return
    with transaction(database):
        receipt = observations.receive(database, found, now)
        if receipt.admitted:
            return
        task = own_turn(agent, database, session_id, comeback_news.wake(item.id), now=now)
        observations.admit(database, receipt.id, task.id)
        review_sources.not_an_origin(database, task.id, next_checks.SOURCE)


def _started(database: sqlite3.Connection, version: str) -> bool:
    """Whether this firing's row already started its work, or was let go."""
    return (
        database.execute(
            "SELECT 1 FROM proactive_observations WHERE source=? AND version=? "
            f"AND stage IN {WAKE_UPS.sql('handled')}",
            (next_checks.SOURCE, version),
        ).fetchone()
        is not None
    )
