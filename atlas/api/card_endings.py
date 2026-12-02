"""Every card Atlas brings on its own ends on time (.scratch/card-lifecycle/spec.md): every
`EVERY`, code withdraws each card past its end time as gone unanswered (`card_expiry.expire_due`)
and lets go of the helpers and approval cards of its work, its drafts with it, then ends each
approval card of Atlas's own work that still waits though its work was stopped
(`card_expiry.left_by_stopped_work`), so a draft on Needs you is one the user can still usefully
send; the first pass after an upgrade ends the ones older releases left. A Lessons offer waiting
past the end of the user's working day ends too, as expired, never as the user's no
(`lesson_offer_cards.past_end`). Engine upkeep on the
task-recovery ticks, beside the hourly tidy-up's model pass rather than in it: it runs whether
proactivity and the rounds are on or off, and never calls the model, so cards leave even when
nothing else can run."""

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
            # One decided meanwhile is no longer waiting, and stays as it was decided.
            with suppress(CardRefused):
                self._desk.dismiss(card_id, by=None, problem=card_expiry.WORK_STOPPED)
        for card_id, waited in lesson_offer_cards.past_end(self._database, now):
            with suppress(CardRefused):
                self._desk.dismiss(
                    card_id, by=None, problem=OFFER_ENDED, ending=Expired(waited=waited)
                )
