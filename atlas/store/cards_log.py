"""The Cards log (GLOSSARY): one line per thing Atlas brought on its own and what became of it, read
from what the store already keeps and never stored itself (.scratch/proactivity-lessons/spec.md).
A line is an Atlas card of Atlas's own work that was on screen on its own (a Finding, a question
card, a stuck card), each approval card or Result that work or a Comeback made, a Wake-up that
ended with no card, and a miss. A routine's run, a brief and a chat's cards get none: the user
asked for that work. Each line's fate is decided once (`card_fates.fate`); Seen is the desktop's
(`card_seen`). Fates read the store as it stands, against `until` as now; the window picks the
work by when its card or change came. `numbers` counts the lines, `cards_log_view.render` writes
them for the Lessons review and `atlas trace cards`."""

import difflib
import json
import sqlite3
import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store import (
    approvals,
    card_dismissals,
    card_expiry,
    card_fates,
    card_outcomes,
    card_seen,
    card_worth,
    comebacks,
    execution_attention,
    execution_cards,
    next_checks,
    observations,
    open_items,
    question_steps,
    stuck_cards,
    wake_up_ends,
    wake_up_rows,
)
from atlas.store.card_fates import Fate
from atlas.store.card_seen import SeenCardKind
from atlas.store.wake_up_rows import WakeUpRow
from atlas.store.worth import Worth

DAY = 24 * 3600.0
# A reply came: someone else wrote on a send's thread within this long of it going.
REPLY_WITHIN = 14 * DAY

# What started the line's work: an app's change, a connection's review, the hourly Round, an Open
# item's due check, a Comeback in the user's chat, or something Atlas follows.
type StartKind = Literal["event", "connection", "round", "check", "comeback", "follow"]
# What was on screen: an Atlas card on its own, an approval card, or a Result.
type ShownAs = Literal["finding", "question", "stuck", "approval", "result"]
# How the card arrived, as far as notices keep it: a Device rang it; its notice still waits (to
# settle, for the user's hours, for a Device); its notice settled before any Device showed it (the
# user was looking, or it went); or no notice at all: a Finding or a Result, which never notify,
# or a card past the day's number, which keeps no notice either (the two can't be told apart).
# Quiet is a card Atlas chose to bring with no ring, for its stated reason (`card_quiet`).
type Arrival = Literal["quiet", "rang", "not yet rung", "settled before ringing", "no notice"]
# What happened after a card that went: a reply on its thread, none in 14 days, none so far, or
# Atlas can't tell whether it went.
type After = Literal["reply came", "no reply", "no reply yet", "can't tell if it went"]

ACTED_ON: frozenset[Fate] = frozenset({"acted as written", "acted after edits", "answered"})
_NOTHING_BROUGHT: frozenset[Fate] = frozenset({"no card", "missed"})
_WENT: frozenset[Fate] = frozenset({"acted as written", "acted after edits", "went by itself"})
# The changes whose rows are records of Atlas's own, never something it brings: a promise kept, a
# meeting's write-up.
_RECORDS = frozenset({"atlas.commitment", "atlas.meeting"})
_STARTS: dict[str, StartKind] = {
    "event": "event",
    "connection": "connection",
    "round": "round",
    "tidy_up": "round",
    "check": "check",
}


@dataclass(frozen=True)
class Started:
    """What started the line's work, with the app (the change's source), the sender's address
    and the thread as the change named them; `row_id` is that Wake-up inbox row."""

    kind: StartKind
    app: str | None = None
    sender: str | None = None
    thread: str | None = None
    row_id: str | None = None


@dataclass(frozen=True)
class Line:
    # When the card came, or the change for a line with no card.
    at: float
    started: Started
    # Its Open item's heading.
    item: str | None
    # The card as `card_seen` keys it; None for a line with no card.
    card: SeenCardKind | None
    card_id: str | None
    shown_as: ShownAs | None
    # An approval card's kind ("email.send"), else what was on screen; "" with no card.
    kind: str
    heading: str
    tag: str | None
    money: Worth | None
    arrival: Arrival | None
    seen_at: float | None
    fate: Fate
    # When the user decided it (a yes, an answer, their Dismiss); None when they didn't.
    decided_at: float | None
    # How much of Atlas's draft the user changed before it went, 0 to 1; None when untouched.
    # The words stay with Your voice.
    edited: float | None
    # The user opened a discussion of the card.
    discussed: bool
    after: After | None
    # For a line with no card: how its Wake-up ended, or why the change slept.
    why: str = ""
    # The user's reason on their Dismiss, when they gave one: a dismissed card's, or a failed one's
    # they took off.
    reason: card_dismissals.DismissReason | None = None

    @property
    def seconds_to_decide(self) -> float | None:
        """From first seen to the user's decision; None unless both are known, in that order."""
        if self.seen_at is None or self.decided_at is None or self.decided_at < self.seen_at:
            return None
        return self.decided_at - self.seen_at


@dataclass(frozen=True)
class Numbers:
    """The weekly number (spec, The Cards log)."""

    days: float
    brought: int
    seen: int
    by_fate: dict[Fate, int]
    # Dismissed, by the user's reason ("" while none was given).
    dismissed_by_reason: dict[str, int]
    rings_a_day: float
    median_seconds_to_decide: float | None
    # The seen cards that asked something of the user (an approval card, a question, a stuck
    # card): Findings and Results ask nothing, so they can't be acted on.
    seen_asking: int
    # Of those, the ones the user acted on: a discussed Finding or a card decided unseen (a
    # Comeback's, in a chat) is in `by_fate` but not here, so the rate never passes 1.
    acted_on: int

    @property
    def acted_on_rate(self) -> float | None:
        """Acted on over the seen cards that asked something; None when none did."""
        return self.acted_on / self.seen_asking if self.seen_asking else None


def lines(database: sqlite3.Connection, since: float, until: float) -> list[Line]:
    """Every line whose card or change came in [since, until), oldest first, its fate as of
    `until`."""
    found: list[Line] = []
    worked: set[str] = set()
    for card in _own_cards(database, since, until):
        made = _card_lines(database, card, until)
        found += made
        if made:
            worked.add(card.task_id)
    rows = [row for row in wake_up_rows.received(database, since, until) if _counts(row)]
    for row in rows:
        if row.task_id and comebacks.item_of(database, row.task_id):
            made = _comeback_lines(database, row, until)
            found += made
            if made:
                worked.add(row.task_id)
    found += _nothing_brought(database, rows, worked, until)
    return sorted(found, key=lambda line: (line.at, line.card_id or ""))


def numbers(log: Sequence[Line], *, days: float) -> Numbers:
    """The lines of `days` days, counted."""
    brought = [line for line in log if line.fate not in _NOTHING_BROUGHT]
    seen = [line for line in brought if line.seen_at is not None]
    decided = [s for line in brought if (s := line.seconds_to_decide) is not None]
    asking = [line for line in seen if line.shown_as not in ("finding", "result")]
    return Numbers(
        days=days,
        brought=len(brought),
        seen=len(seen),
        by_fate=dict(Counter(line.fate for line in log)),
        dismissed_by_reason=dict(
            Counter(line.reason or "" for line in log if line.fate == "dismissed")
        ),
        rings_a_day=sum(line.arrival == "rang" for line in log) / days if days > 0 else 0.0,
        median_seconds_to_decide=statistics.median(decided) if decided else None,
        seen_asking=len(asking),
        acted_on=sum(line.fate in ACTED_ON for line in asking),
    )


def _own_cards(
    database: sqlite3.Connection, since: float, until: float
) -> list[execution_cards.Card]:
    rows = database.execute(
        "SELECT task_id FROM execution_cards WHERE scheduled_at>=? AND scheduled_at<? "
        "ORDER BY scheduled_at,task_id",
        (since, until),
    ).fetchall()
    found = [execution_cards.find(database, str(task_id)) for (task_id,) in rows]
    return [
        card
        for card in found
        if card is not None and execution_cards.atlas_initiated(database, card.task_id)
    ]


def _counts(row: WakeUpRow) -> bool:
    """Whether the row is a change or a look Atlas could bring something of: not the user's own
    message, not a record of Atlas's own, not the tidy-up of cards already brought."""
    return not row.from_user and row.source not in _RECORDS and row.origin != "tidy_up"


@dataclass(frozen=True)
class _Work:
    """What one piece of Atlas's own work holds that its lines share."""

    started: Started
    item: str | None
    until: float
    # The Atlas card owning it, and why Atlas withdrew that card when it did.
    owner: execution_cards.Card | None
    owner_withdrawn: card_fates.Withdrawn | None
    # The tasks its notices may name.
    tasks: tuple[str, ...]


def _card_lines(
    database: sqlite3.Connection, card: execution_cards.Card, until: float
) -> list[Line]:
    family = tuple(task for task, _, _ in execution_cards.family(database, card.task_id))
    dismissal = card_dismissals.find(database, card.task_id)
    work = _Work(
        started=_started(database, card),
        item=_item(database, card.open_item_id),
        until=until,
        owner=card,
        owner_withdrawn=card_fates.withdrawn(dismissal.withdrawn_reason) if dismissal else None,
        tasks=(card.task_id,),
    )
    results = _results(database, family)
    ids = [
        card_id
        for card_id in [*execution_cards.reviews(database, card.task_id), *results]
        if _owned_by(database, card_id, card.task_id)
    ]
    proposed = approvals.find_cards(database, ids)
    found = _approval_lines(database, work, proposed, results=set(results))
    shape = _shape(database, card, family, dismissal, holds_cards=bool(proposed))
    if shape is not None:
        worth = card_worth.worth_of_cards(database, ids)
        money = next((worth[each] for each in ids if each in worth), None)
        found.insert(0, _atlas_line(database, work, card, shape, family, dismissal, money))
    return found


def _comeback_lines(database: sqlite3.Connection, row: WakeUpRow, until: float) -> list[Line]:
    """The approval cards a Comeback left in the user's chat: its own turn's and its helpers'."""
    assert row.task_id is not None
    tree = _tree(database, row.task_id)
    marks = ",".join("?" * len(tree))
    ids = [
        str(card_id)
        for (card_id,) in database.execute(
            f"SELECT card_id FROM action_reviews WHERE task_id IN ({marks})", tree
        )
    ]
    results = _results(database, tree)
    work = _Work(
        started=_started_by(row, "comeback"),
        item=_item(database, comebacks.item_of(database, row.task_id)),
        until=until,
        owner=None,
        owner_withdrawn=None,
        tasks=(row.task_id,),
    )
    proposed = approvals.find_cards(database, [*ids, *results])
    return _approval_lines(database, work, proposed, results=set(results))


def _nothing_brought(
    database: sqlite3.Connection, rows: Iterable[WakeUpRow], worked: set[str], until: float
) -> list[Line]:
    """A line for each Wake-up that ended with nothing brought (its first row, as its work's), and
    for each change left asleep that the user then answered themselves: one per thread."""
    found: list[Line] = []
    missed_threads: set[tuple[str, str]] = set()
    for row in rows:
        if row.woke is False and row.task_id is None:
            why = "the Decision model left it asleep"
        elif row.task_id and row.task_id not in worked and _starts(database, row):
            end = wake_up_ends.of(database, [row.id], now=until).get(row.id)
            if end is None or not _ended_with_nothing(end):
                continue
            why = end.said
        else:
            continue
        missed = observations.replied_since(
            database, row.id, row.received_at, before=row.received_at + observations.MISS_WITHIN
        )
        if row.task_id is None and not missed:
            continue
        thread = (row.connection_id, row.thread)
        if missed and thread in missed_threads:
            continue
        if missed:
            missed_threads.add(thread)
        found.append(
            Line(
                at=row.received_at,
                started=_started_by(row, _kind_of(database, row)),
                item=None,
                card=None,
                card_id=None,
                shown_as=None,
                kind="",
                heading="",
                tag=None,
                money=None,
                arrival=None,
                seen_at=None,
                fate=card_fates.fate(card_fates.NothingBrought(missed=missed), now=until),
                decided_at=None,
                edited=None,
                discussed=False,
                after=None,
                why=why,
            )
        )
    return found


def _ended_with_nothing(end: wake_up_ends.End) -> bool:
    return end.ending in ("dropped", "failed") or (end.ending == "done" and end.how == "nothing")


def _starts(database: sqlite3.Connection, row: WakeUpRow) -> bool:
    """Whether `row` started its work, rather than joining work another row started."""
    assert row.task_id is not None
    first = wake_up_rows.first_of(database, row.task_id)
    return first is not None and first.id == row.id


def _kind_of(database: sqlite3.Connection, row: WakeUpRow) -> StartKind:
    if row.task_id and comebacks.item_of(database, row.task_id):
        return "comeback"
    return _STARTS.get(row.origin, "event")


def _started(database: sqlite3.Connection, card: execution_cards.Card) -> Started:
    row = wake_up_rows.find(database, card.origin_id) if card.origin_id else None
    row = row or wake_up_rows.first_of(database, card.task_id)
    if row is not None:
        return _started_by(row, _kind_of(database, row))
    kind: StartKind = (
        "follow" if card.origin_kind == "follow" else _STARTS.get(card.origin_kind, "event")
    )
    return Started(kind)


def _started_by(row: WakeUpRow, kind: StartKind) -> Started:
    sender = row.sender if row.source != next_checks.SOURCE else None
    return Started(kind, app=row.source, sender=sender, thread=row.thread, row_id=row.id)


def _item(database: sqlite3.Connection, item_id: str | None) -> str | None:
    found = open_items.get(database, item_id) if item_id else None
    return found.text if found else None


def _tree(database: sqlite3.Connection, task_id: str) -> tuple[str, ...]:
    """The task and every helper under it."""
    return tuple(
        str(each)
        for (each,) in database.execute(
            "WITH RECURSIVE tree(id) AS (SELECT ? UNION SELECT t.id FROM tasks t "
            "JOIN tree ON t.parent_id=tree.id) SELECT id FROM tree",
            (task_id,),
        )
    )


def _results(database: sqlite3.Connection, tasks: Sequence[str]) -> list[str]:
    """The Results of `tasks`: actions carried out with nobody deciding, by what let each go."""
    marks = ",".join("?" * len(tasks))
    return [
        str(card_id)
        for (card_id,) in database.execute(
            f"SELECT action_id FROM requested_actions WHERE task_id IN ({marks}) "
            "AND allowed_by IS NOT NULL",
            tuple(tasks),
        )
    ]


def _owned_by(database: sqlite3.Connection, card_id: str, owner: str) -> bool:
    """Whether the approval card is the Atlas card's own work's, not the user's discussion of it."""
    row = database.execute(
        "SELECT task_id FROM action_reviews WHERE card_id=? "
        "UNION ALL SELECT task_id FROM requested_actions WHERE action_id=? LIMIT 1",
        (card_id, card_id),
    ).fetchone()
    return (
        bool(row) and execution_cards.owning_card(database, str(row[0]), discussions=False) == owner
    )


def _shape(
    database: sqlite3.Connection,
    card: execution_cards.Card,
    family: Sequence[str],
    dismissal: card_dismissals.Dismissal | None,
    *,
    holds_cards: bool,
) -> card_fates.Shape | None:
    """How the Atlas card was on screen on its own, when it was: stuck, asking, or a Finding,
    which carries words and none of its work's approval cards (those are on screen instead). A
    status card is Atlas's own housekeeping, never a Finding."""
    if execution_cards.is_status(database, card.task_id):
        return None
    marks = ",".join("?" * len(family))
    withdrawn_as = dismissal.withdrawn_reason if dismissal else None
    if (
        stuck_cards.find(database, card.task_id) is not None
        or card_expiry.unanswered_kind(withdrawn_as) == "stuck"
        or database.execute(
            "SELECT 1 FROM task_notifications WHERE task_id=? AND kind='stuck' LIMIT 1",
            (card.task_id,),
        ).fetchone()
    ):
        return "stuck"
    if database.execute(
        f"SELECT 1 FROM task_steps WHERE task_id IN ({marks}) AND {question_steps.ASKED} LIMIT 1",
        tuple(family),
    ).fetchone():
        return "question"
    shown = card.shown_at is not None or dismissal is not None
    if (card.communication or "").strip() and shown and not holds_cards:
        return "finding"
    return None


def _atlas_line(
    database: sqlite3.Connection,
    work: _Work,
    card: execution_cards.Card,
    shape: card_fates.Shape,
    family: Sequence[str],
    dismissal: card_dismissals.Dismissal | None,
    money: Worth | None,
) -> Line:
    marks = ",".join("?" * len(family))
    answered_at = database.execute(
        f"SELECT MIN(answered_at) FROM execution_answers WHERE task_id IN ({marks})",
        tuple(family),
    ).fetchone()[0]
    stuck_now = stuck_cards.find(database, card.task_id) is not None
    by_user = dismissal is not None and dismissal.withdrawn_reason is None
    answered = {
        "question": answered_at is not None,
        "stuck": not stuck_now and dismissal is None,
        "finding": card.discussion_session_id is not None,
    }[shape]
    seen_at = card_seen.first_seen(database, [(card.task_id, "atlas")]).get((card.task_id, "atlas"))
    came = card.shown_at or card.scheduled_at
    decided_at = answered_at if shape == "question" else None
    if by_user and dismissal is not None:
        decided_at = dismissal.dismissed_at
    closed = decided_at or (dismissal.dismissed_at if dismissal else None) or work.until
    aside = execution_attention.find(database, card.task_id).until_at
    facts = card_fates.AtlasFacts(
        shape=shape,
        dismissed_by_user=by_user,
        withdrawn=work.owner_withdrawn,
        answered=answered,
        waits_now=bool(execution_cards.user_waits(database, card.task_id)) or stuck_now,
        aside=aside is not None and aside > work.until,
        on_home=shape == "finding" and card.visible and work.until - came < DAY,
        seen_at=seen_at,
        user_wrote_while_open=_user_wrote(database, work, came, closed),
    )
    return Line(
        at=came,
        started=work.started,
        item=work.item,
        card="atlas",
        card_id=card.task_id,
        shown_as=shape,
        kind=shape,
        heading=card.title,
        tag=card.chosen_category,
        money=money,
        arrival="no notice" if shape == "finding" else _arrival(database, work, None, came, closed),
        seen_at=seen_at,
        fate=card_fates.fate(facts, now=work.until),
        reason=card_dismissals.reason_of(database, card.task_id) if by_user else None,
        decided_at=decided_at if (answered or by_user) else None,
        edited=None,
        discussed=card.discussion_session_id is not None,
        after=None,
    )


def _approval_lines(
    database: sqlite3.Connection,
    work: _Work,
    cards: Sequence[approvals.Card],
    *,
    results: set[str],
) -> list[Line]:
    ends = card_outcomes.endings(database, cards)
    seen = card_seen.first_seen(database, [(card.id, "approval") for card in cards])
    worth = card_worth.worth_of_cards(database, [card.id for card in cards])
    return [
        _approval_line(
            database,
            work,
            card,
            result=card.id in results,
            ending=ends.get(card.id),
            seen_at=seen.get((card.id, "approval")),
            money=worth.get(card.id),
        )
        for card in cards
        if not _held(card, cards)
    ]


def _held(card: approvals.Card, cards: Sequence[approvals.Card]) -> bool:
    """Whether an Auto Review card among `cards` holds `card`: that card is the one on screen."""
    return any(other.payload.get("holds") == card.id for other in cards if other.id != card.id)


def _approval_line(
    database: sqlite3.Connection,
    work: _Work,
    card: approvals.Card,
    *,
    result: bool,
    ending: card_outcomes.Ending | None,
    seen_at: float | None,
    money: Worth | None,
) -> Line:
    outcome = card_outcomes.card_outcome(card, ending)
    closed = card.decided_at or work.until
    aside = database.execute(
        "SELECT until_at FROM approval_attention WHERE card_id=?", (card.id,)
    ).fetchone()
    taken = card.status == "dismissed" and card.decided_by is None
    facts = card_fates.ApprovalFacts(
        outcome=outcome.state,
        result=result,
        edited=card.proposed_payload is not None,
        aside=aside is not None and aside[0] > work.until,
        seen_at=seen_at,
        user_wrote_while_open=_user_wrote(database, work, card.created_at, closed),
        owner_withdrawn=work.owner_withdrawn if taken else None,
    )
    fate = card_fates.fate(facts, now=work.until)
    return Line(
        at=card.created_at,
        started=work.started,
        item=work.item,
        card="approval",
        card_id=card.id,
        shown_as="result" if result else "approval",
        kind=card.kind,
        heading=card.heading or card.summary,
        tag=(work.owner and work.owner.chosen_category) or (money.book if money else None),
        money=money,
        arrival="no notice"
        if result
        else _arrival(database, work, card.id, card.created_at, closed),
        seen_at=seen_at,
        fate=fate,
        reason=card_dismissals.reason_of(database, card.id)
        if fate in ("dismissed", "failed")
        else None,
        decided_at=card.decided_at if card.decided_by is not None else None,
        edited=_edited(card) if fate == "acted after edits" else None,
        discussed=bool(work.owner and work.owner.discussion_session_id),
        after=_after(database, work, card, fate, outcome.state),
    )


def _user_wrote(database: sqlite3.Connection, work: _Work, opened: float, closed: float) -> bool:
    """Whether the user wrote on the line's thread themselves between `opened` and `closed`."""
    row = work.started.row_id
    return bool(row) and observations.replied_since(database, row, opened, before=closed)


def _arrival(
    database: sqlite3.Connection, work: _Work, card_id: str | None, came: float, closed: float
) -> Arrival:
    """How the card's notice went: its own (an approval card's posted by itself), or its work's
    notice of what it needs raised while the card waited."""
    marks = ",".join("?" * len(work.tasks))
    if database.execute(
        f"SELECT 1 FROM card_quiet WHERE task_id IN ({marks})", work.tasks
    ).fetchone():
        return "quiet"
    kinds = "('approval')" if card_id else "('question','stuck')"
    notices = database.execute(
        "SELECT delivered,device_id FROM task_notifications WHERE card_id=? OR "
        f"(card_id IS NULL AND task_id IN ({marks}) AND kind IN {kinds} "
        "AND created_at>=? AND created_at<=?)",
        (card_id, *work.tasks, came - 1, closed),
    ).fetchall()
    if any(device for _, device in notices):
        return "rang"
    if any(not delivered for delivered, _ in notices):
        return "not yet rung"
    return "settled before ringing" if notices else "no notice"


def _after(
    database: sqlite3.Connection,
    work: _Work,
    card: approvals.Card,
    fate: Fate,
    state: card_outcomes.OutcomeState,
) -> After | None:
    if state == "cant_tell":
        return "can't tell if it went"
    row = work.started.row_id
    if fate not in _WENT or row is None:
        return None
    went = card.decided_at or card.created_at
    if observations.replied_since(database, row, went, before=went + REPLY_WITHIN, by="others"):
        return "reply came"
    return "no reply" if work.until - went >= REPLY_WITHIN else "no reply yet"


def _edited(card: approvals.Card) -> float | None:
    """How much of Atlas's draft the user changed, 0 to 1, over every word the two versions
    hold; the words never leave here."""
    if card.proposed_payload is None:
        return None
    before, after = _words(card.proposed_payload), _words(card.payload)
    return round(1 - difflib.SequenceMatcher(None, before, after, autojunk=False).ratio(), 2)


def _words(payload: object) -> str:
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict):
        fields = cast(dict[str, object], payload)
        return "\n".join(_words(fields[key]) for key in sorted(fields))
    if isinstance(payload, list):
        return "\n".join(_words(each) for each in cast(list[object], payload))
    return "" if payload is None else json.dumps(payload)
