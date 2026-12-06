"""Where an Atlas card stands for the user, the one answer to "is this card live?" Its
stored standing is read through one SQL expression (`STANDING`) and its named groups (`where`),
and a Finding's fade off Home through one rule (`faded`); every reader of a card's standing reads
these instead of spelling out `visible`, `declined` and `until_at`. A card is dismissed while
`execution_attention.declined` is set, the one stored fact: its `card_dismissals` row only says
when, its heading and Atlas's reason, read while the card is dismissed (`card_dismissals.find`)."""

import sqlite3
from typing import TYPE_CHECKING, Literal

from atlas.store import card_moments, working_day

if TYPE_CHECKING:
    from atlas.store.execution_cards import Card

type Stored = Literal["to_come", "out_of_view", "shown", "set_aside", "dismissed"]

type Standing = Literal["not_shown", "live", "set_aside", "faded", "dismissed"]

type Group = Literal["shown", "outstanding", "kept"]

GROUPS: dict[Group, tuple[Stored, ...]] = {
    "shown": ("shown",),
    "outstanding": ("shown", "set_aside", "to_come"),
    "kept": ("to_come", "out_of_view", "shown", "set_aside"),
}

# `execution_cards c` and its `execution_attention a`, which every query reading `STANDING` joins.
JOIN = "LEFT JOIN execution_attention a ON a.task_id=c.task_id"

STANDING = (
    "(CASE WHEN COALESCE(a.declined,0)=1 THEN 'dismissed' "
    "WHEN a.until_at IS NOT NULL THEN 'set_aside' "
    "WHEN c.visible=1 THEN 'shown' "
    "WHEN c.shown_at IS NULL THEN 'to_come' ELSE 'out_of_view' END)"
)


def where(group: Group) -> str:
    """The SQL condition holding for a card whose stored standing is in `group`; the query joins
    `JOIN`."""
    return f"{STANDING} IN (" + ",".join(f"'{stored}'" for stored in GROUPS[group]) + ")"


def of(database: sqlite3.Connection, task_id: str) -> tuple[Stored, float | None] | None:
    """The card's stored standing, with the morning it is set aside until; None for no card."""
    row = database.execute(
        f"SELECT {STANDING},a.until_at FROM execution_cards c {JOIN} WHERE c.task_id=?",
        (task_id,),
    ).fetchone()
    return (row[0], row[1]) if row else None


def standing(stored: Stored, *, faded: bool) -> Standing:
    """The card's standing for the user: dismissed or set aside as stored, else faded when its
    fade came (`faded`), else live when shown."""
    if stored in ("dismissed", "set_aside"):
        return stored
    if faded:
        return "faded"
    return "live" if stored == "shown" else "not_shown"


def faded(
    database: sqlite3.Connection,
    card: "Card",
    *,
    needs_you: bool,
    status: str,
    now: float,
    day: working_day.WorkingDay,
) -> bool:
    """A Finding the user never touched (`needs_you`, as the caller reads it) whose work
    completed, once the working `day` it came in front of them in has ended, or its own moment
    (`card_moments`) came first."""
    came = card.shown_at if card.shown_at is not None else card.scheduled_at
    ends = day.end_after(came)
    moment = card_moments.until(database, card.task_id)
    if moment is not None:
        ends = min(ends, moment)
    return (
        not needs_you
        and status == "completed"
        and card.discussion_session_id is None
        and now >= ends
    )
