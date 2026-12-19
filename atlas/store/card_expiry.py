"""Every card Atlas brings on its own ends on time: a question or stuck card ends at the earliest
of the card's own moment, its Open item's deadline and the end of the user's working day; a
ready-to-approve card keeps a 72-hour window unless an explicit deadline or moment comes sooner."""

import sqlite3
from dataclasses import dataclass, field

from atlas.store import (
    action_reviews,
    approval_attention,
    approvals,
    card_liveness,
    card_moments,
    execution_attention,
    execution_cards,
    open_item_notes,
    open_items,
    stuck_cards,
    tasks,
    waits,
    working_day,
)

_KINDS = {"question": "question", "approval": "ready to approve", "stuck": "stuck"}
_UNANSWERED = {
    "question": (
        "This question went unanswered in time. Atlas didn't pick for you, and keeps following "
        "what it was about."
    ),
    "ready to approve": (
        "This ready-to-approve card went unanswered in time. Nothing was sent or approved, and "
        "the item is still open."
    ),
    "stuck": (
        "This stuck card went unanswered in time. Atlas raises it again the next time its work "
        "hits the same block."
    ),
}


def unanswered_kind(reason: str | None) -> str | None:
    """The kind of card (question, ready to approve, stuck) that `reason`, a withdrawn card's
    reason, says went unanswered at its End time; None for any other reason."""
    return next((kind for kind, said in _UNANSWERED.items() if said == reason), None)


DEADLINE = "its Open item's deadline"
DAY_END = "the end of the user's working day"
APPROVAL_WINDOW = "three days without an answer"
APPROVAL_WINDOW_SECONDS = 72 * 3600.0


@dataclass(frozen=True)
class Expiry:
    kind: str
    at: float
    why: str = field(default=DAY_END, compare=False)


def of(
    database: sqlite3.Connection, task_id: str, day: working_day.WorkingDay | None = None
) -> Expiry | None:
    """When the card leaves Home, by what it waits on, in the user's working `day` (as config.yaml
    says now when not given); None when it isn't a card. With several waits, the first to end."""
    row = database.execute(
        "SELECT COALESCE(shown_at,scheduled_at),open_item_id FROM execution_cards WHERE task_id=?",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    came, item_id = row
    day = day or working_day.current()
    began = [
        (wait.since, _KINDS[need])
        for wait in execution_cards.user_waits(database, task_id)
        if (need := waits.need(wait.reason)) is not None
    ]
    stuck = database.execute(
        "SELECT stuck_at FROM stuck_cards WHERE task_id=?", (task_id,)
    ).fetchone()
    if stuck is not None:
        began.append((stuck[0], "stuck"))
    moment = card_moments.find(database, task_id)
    if not began:
        return _earliest("result", [(day.end_after(came), DAY_END), *_own(moment)])
    item = open_items.get(database, item_id) if item_id else None
    deadline = item.deadline if item else None
    return min(
        (_end(kind, day, since, max(since, came), deadline, moment) for since, kind in began),
        key=lambda expiry: expiry.at,
    )


def _end(
    kind: str,
    day: working_day.WorkingDay,
    since: float,
    began: float,
    deadline: float | None,
    moment: card_moments.Moment | None,
) -> Expiry:
    ends = (
        [(began + APPROVAL_WINDOW_SECONDS, APPROVAL_WINDOW)]
        if kind == "ready to approve"
        else [(day.end_after(began), DAY_END)]
    )
    if deadline is not None and deadline > began:
        ends.append((deadline, DEADLINE))
    if moment is not None and moment.at > since:
        ends += _own(moment)
    return _earliest(kind, ends)


def _own(moment: card_moments.Moment | None) -> list[tuple[float, str]]:
    return [(moment.at, moment.why)] if moment is not None else []


def _earliest(kind: str, ends: list[tuple[float, str]]) -> Expiry:
    at, why = min(ends, key=lambda end: end[0])
    return Expiry(kind, at, why)


def expire_due(database: sqlite3.Connection, now: float) -> list[str]:
    """Withdraw every question, ready-to-approve and stuck card in front of the user past its end
    time, saying it went unanswered. Returns the stopped tasks, whose helpers, reviews and holds
    the caller lets go. A card set aside with Not now waits for its morning."""
    rows = database.execute(
        "SELECT c.task_id,c.open_item_id,c.origin_kind,c.origin_id FROM execution_cards c "
        f"{card_liveness.JOIN} WHERE {card_liveness.where('shown')}"
    ).fetchall()
    aside = approval_attention.owners_aside(database)
    day = working_day.current()
    stopped: list[str] = []
    for task_id, item_id, origin_kind, origin_id in rows:
        if task_id in aside:
            continue
        expiry = of(database, task_id, day)
        if expiry is None or expiry.kind == "result" or expiry.at > now:
            continue
        questions = [
            question
            for wait in execution_cards.user_waits(database, task_id)
            if wait.reason == waits.ANSWER
            and (question := execution_attention.question_id(database, wait.task_id)) is not None
        ]
        withdrawn = execution_attention.withdraw(database, task_id, now, _UNANSWERED[expiry.kind])
        if withdrawn is None:
            continue
        stopped += withdrawn
        if origin_kind == "follow":
            stuck_cards.release(database, origin_id)
        if item_id:
            open_item_notes.went_unanswered(
                database, item_id, task_id, expiry.kind, expiry.at, questions
            )
    return stopped


WORK_STOPPED = "Its work stopped, so this ended with it. Nothing was sent or done."


def left_by_stopped_work(database: sqlite3.Connection) -> list[str]:
    """The approval cards of Atlas's own work still waiting though the work that made them was
    stopped, so they can never go; the caller ends each one. One the user brought back, a chat's,
    and one made in the user's own discussion of a card are left out."""
    left: list[str] = []
    for card in approvals.waiting_cards(database):
        made_by = action_reviews.task_for(database, card.id)
        if (
            made_by is not None
            and "stopped" in {made_by.status, tasks.root(database, made_by).status}
            and execution_cards.owning_card(database, made_by.id, discussions=False) is not None
        ):
            left.append(card.id)
    return left
