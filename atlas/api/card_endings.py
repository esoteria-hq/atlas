"""Every card Atlas brings on its own ends on time: withdrawn past its end time."""

import sqlite3
from contextlib import suppress

from atlas.api.approval_cards import ApprovalDesk
from atlas.approvals.approvals import CardRefused
from atlas.harness.agent import Agent
from atlas.store import card_expiry, lesson_offer_cards
from atlas.store.card_outcomes import Expired

# How often cards past their end time are looked for: a card leaves within this of its end.
EVERY = 300.0
OFFER_ENDED = "Nobody answered this offer by the end of the day, so nothing changed."


class CardEndings:
    """The end-time tick on the task-recovery upkeep, remembering its last pass."""

    def __init__(self, agent: Agent, database: sqlite3.Connection, desk: ApprovalDesk | None):
        self._agent, self._database, self._desk = agent, database, desk
        self._last: float | None = None

    def tick(self, now: float) -> None:
        if self._last is not None and now - self._last < EVERY:
            return
        self._last = now
        for task_id in card_expiry.expire_due(self._database, now):
            self._agent.stop_descendants(task_id)
            if self._desk is not None:
                self._desk.withdraw_task(task_id)
        if self._desk is None:
            return
        for card_id in card_expiry.left_by_stopped_work(self._database):
            with suppress(CardRefused):
                self._desk.dismiss(card_id, by=None, problem=card_expiry.WORK_STOPPED)
        for card_id, waited in lesson_offer_cards.past_end(self._database, now):
            with suppress(CardRefused):
                self._desk.dismiss(
                    card_id, by=None, problem=OFFER_ENDED, ending=Expired(waited=waited)
                )
