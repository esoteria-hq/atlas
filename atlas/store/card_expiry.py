"""Every card Atlas brings on its own ends on time (.scratch/card-lifecycle/spec.md): a question, a
ready-to-approve card (a money card too) and a stuck card end at the earliest of the card's own
moment (`card_moments`, set by the run that made it), their Open item's deadline and the end of
the user's working day (`working_day`), each current wait counted from when it began, or from when
the card came in front of the user if later; a moment past the end of the day is cut back to it,
so it only ever makes a card leave sooner. A result fades off Home at the earlier of its moment
and the end of its day (`card_liveness.faded`) and stays in What Atlas did. `expire_due`
withdraws each card past its end time as gone unanswered: kept in history with why, its work
stopped, never an answer for the user, never closing the Open item behind it, and Bring back
works; its drafts end with it (`execution_attention.withdraw`), and so does any waiting approval
card of Atlas's own work that was stopped (`left_by_stopped_work`). A chat's cards and documents
are not Atlas cards, and are untouched."""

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

# A card's kind in the user's words, by what its wait needs of them (`waits.need`).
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


# Why a card ends when it does, when it isn't its own moment's why.
DEADLINE = "its Open item's deadline"
DAY_END = "the end of the user's working day"


@dataclass(frozen=True)
class Expiry:
    """A card's kind in the user's words, when it leaves Home and why then."""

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
    ends = [(day.end_after(began), DAY_END)]
    # A deadline already past when the wait began (an outcome past its deadline's own stuck card)
    # says nothing about how long the card is useful.
    if deadline is not None and deadline > began:
        ends.append((deadline, DEADLINE))
    # The card's own moment is the work's word on the card, so it holds even when the card comes
    # back later from Not now; a wait the card's work began only after it is about something new.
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
    time, saying it went unanswered, its work stopped; its Open item's Decisions asked keeps that it
    went unanswered, whatever its kind (`open_item_notes.went_unanswered`), and Bring back looks at
    its Open item again (`execution_attention.bring_back`). A stuck card's thing is no longer held
    stopped, so the same block raises a fresh card. Returns the stopped tasks, whose helpers,
    reviews and holds the caller lets go. A card set aside with Not now, or whose approval card is,
    isn't withdrawn while it is: it waits for its morning, and its day starts again when it is
    back. A result simply fades."""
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
        try:
            stopped += execution_attention.withdraw(
                database, task_id, now, _UNANSWERED[expiry.kind]
            )
        except ValueError:
            continue
        if origin_kind == "follow":
            # The withdraw held the card's thing stopped as the user's Stop would; going
            # unanswered isn't a Stop, so the next time it gets stuck it raises a card again.
            stuck_cards.withdraw(database, origin_id)
        if item_id:
            open_item_notes.went_unanswered(
                database, item_id, task_id, expiry.kind, expiry.at, questions
            )
    return stopped


# What an approval card that ended with its stopped work says, kept on it: a draft, a held
# action, a money card or a sign-in alike.
WORK_STOPPED = "Its work stopped, so this ended with it. Nothing was sent or done."


def left_by_stopped_work(database: sqlite3.Connection) -> list[str]:
    """The approval cards of Atlas's own work still waiting though the work that made them was
    stopped, so they can never go (`action_reviews.check`): ones whose stop let go of nothing
    (its card never showed, or older releases' withdraws, which let go only of the work they
    stopped themselves). The caller ends each one, so Needs you shows only drafts the user can
    still usefully send. One the user brought back is of work that wasn't stopped, and stays; a
    chat's, and one made in the user's own discussion of a card, keep a chat's rules."""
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
