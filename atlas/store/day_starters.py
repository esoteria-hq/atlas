"""The day's starters an empty new chat offers, kept as Atlas wrote them
(.scratch/personal-suggestions/spec.md, decision 6): up to two from the user's day, each resting on
one fact of that day, and up to four to try, with what they were written from (`Basis`). A starter
does not outlive its fact: a from-the-day one stands while its fact is still one of the day's, and
every one only on the day and for the user it was written for (`standing`). One call for them goes
at a time (`claim`), and only the call holding the claim keeps or releases. Forget everything
clears them."""

import json
import re
import sqlite3
from collections.abc import Collection
from dataclasses import asdict, dataclass
from typing import cast

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.store.page_suggestions import SuggestionIcon, cut_label, icon_of, is_card_word, said

FROM_DAY = 2
TO_TRY = 4
# The words go in the chat box and, for the first, are said over Home: one line of a request, and
# the label they are recorded under when shown and picked (`suggestion.shown`'s 80).
WORDS_CHARS = 80
LINE_CHARS = 70
# A to-try label is a chip in a row of four.
LABEL_CHARS = 28
STARTS_CHARS = 60
# A starter that says Needs you: it may rest only on a card Needs you shows, since the empty
# Needs you says the first starter.
_NEEDS_YOU = re.compile(r"\bneeds you\b", re.IGNORECASE)


@dataclass(frozen=True)
class FromDay:
    icon: SuggestionIcon
    words: str
    line: str
    # The fact of the day it rests on, as the day's facts hold it.
    rests_on: str


@dataclass(frozen=True)
class ToTry:
    icon: SuggestionIcon
    label: str
    starts: str


@dataclass(frozen=True)
class Basis:
    """What starters are written from: the user's day (YYYY-MM-DD), who the user is (a hash of
    what of them a starter can rest on) and the facts of their day."""

    day: str
    user_key: str
    facts: tuple[str, ...]
    # A hash of the starters the user ignored: one more ignored makes the starters stale, never
    # hidden. What they picked lately is only colour for the next call, so a pick alone prepares
    # none.
    history_key: str = ""


@dataclass(frozen=True)
class Starters:
    from_day: tuple[FromDay, ...] = ()
    to_try: tuple[ToTry, ...] = ()


@dataclass(frozen=True)
class Kept:
    basis: Basis
    starters: Starters
    # When the kept starters were written; None while none ever were.
    written_at: float | None
    # When a call for new ones began, while one goes.
    preparing_at: float | None
    # When the last call failed, until one lands.
    failed_at: float | None = None


def written(answer: object, facts: tuple[str, ...], on_needs_you: Collection[str] = ()) -> Starters:
    """The starters in a model's answer that can be shown: a from-the-day one only when it rests
    on one of `facts`, and one that says Needs you only when that fact is one of `on_needs_you`
    (a card Needs you shows: never a chat's draft); each once by its words, none worded as a
    card's own word, each part within its count and characters."""
    fields = cast(dict[str, object], answer) if isinstance(answer, dict) else {}
    from_day: list[FromDay] = []
    seen: set[str] = set()
    for item in _items(fields.get("from_day")):
        words, line = _one_line(item.get("words")), _one_line(item.get("line"))
        fact = rests_on(_one_line(item.get("rests_on")), facts)
        if not words or len(words) > WORDS_CHARS or fact is None:
            continue
        says_needs_you = _NEEDS_YOU.search(f"{words}\n{line}") is not None
        if (says_needs_you and fact not in on_needs_you) or not _new(words, seen):
            continue
        from_day.append(
            FromDay(icon_of(item.get("icon")), words, cut_label(line, LINE_CHARS), fact)
        )
        if len(from_day) == FROM_DAY:
            break
    to_try: list[ToTry] = []
    for item in _items(fields.get("to_try")):
        label, starts = _one_line(item.get("label")), _one_line(item.get("starts"))
        if not label or not starts or len(starts) > STARTS_CHARS or not _new(label, seen):
            continue
        to_try.append(ToTry(icon_of(item.get("icon")), cut_label(label, LABEL_CHARS), f"{starts} "))
        if len(to_try) == TO_TRY:
            break
    return Starters(tuple(from_day), tuple(to_try))


def rests_on(copied: str, facts: tuple[str, ...]) -> str | None:
    """The one of `facts` the model's `copied` copies, with or without the label it was shown
    under; None when it copies none."""
    wanted = {said(copied), said(copied.split(": ", 1)[-1])} - {""}
    return next((fact for fact in facts if said(fact) in wanted), None)


def standing(kept: Kept | None, now: Basis, ignored: Collection[str] = ()) -> Starters | None:
    """What of the kept starters still stands for `now`, of those from the day each whose fact is
    still one of the day's, none of them one the user ignored (by its words or label); None while
    none were written for this day and for who the user is."""
    if kept is None or kept.written_at is None:
        return None
    if (kept.basis.day, kept.basis.user_key) != (now.day, now.user_key):
        return None
    facts = set(now.facts)
    gone = {said(label) for label in ignored}
    return Starters(
        tuple(
            one
            for one in kept.starters.from_day
            if one.rests_on in facts and said(one.words) not in gone
        ),
        tuple(one for one in kept.starters.to_try if said(one.label) not in gone),
    )


def kept(database: sqlite3.Connection) -> Kept | None:
    row = database.execute(
        "SELECT day, user_key, facts, starters, written_at, preparing_at, failed_at, history_key"
        " FROM day_starters WHERE id = 1"
    ).fetchone()
    if row is None:
        return None
    facts = tuple(str(fact) for fact in cast(list[object], json.loads(row[2])))
    stored = cast(dict[str, list[dict[str, str]]], json.loads(row[3]))
    starters = Starters(
        tuple(
            FromDay(icon_of(one["icon"]), one["words"], one["line"], one["rests_on"])
            for one in stored.get("from_day", [])
        ),
        tuple(
            ToTry(icon_of(one["icon"]), one["label"], one["starts"])
            for one in stored.get("to_try", [])
        ),
    )
    return Kept(Basis(row[0], row[1], facts, row[7]), starters, row[4], row[5], row[6])


def claim(database: sqlite3.Connection, *, now: float, going_for: float) -> float | None:
    """Begin a call for new starters, unless one began less than `going_for` seconds ago: this
    call's claim, which it keeps or releases by, or None when it may not go."""
    with transaction(database):
        database.execute("INSERT OR IGNORE INTO day_starters (id) VALUES (1)")
        changed = database.execute(
            "UPDATE day_starters SET preparing_at = ?"
            " WHERE id = 1 AND (preparing_at IS NULL OR preparing_at < ?)",
            (now, now - going_for),
        ).rowcount
    return now if changed == 1 else None


def release(database: sqlite3.Connection, claim: float, *, failed_at: float | None = None) -> None:
    """The call that holds `claim` ended without starters to keep, cut off or, at `failed_at`,
    failed: what was kept stays, and another call may begin. A call a Forget overtook changes
    nothing: its claim is gone, and a later call's stands."""
    with transaction(database):
        database.execute(
            "UPDATE day_starters SET preparing_at = NULL, failed_at = COALESCE(?, failed_at)"
            " WHERE id = 1 AND preparing_at = ?",
            (failed_at, claim),
        )


def keep(
    database: sqlite3.Connection, claim: float, basis: Basis, starters: Starters, *, now: float
) -> None:
    """Keep what the call that holds `claim` wrote, and what it wrote it from; the call has ended.
    Nothing is kept when its claim is gone: a Forget cleared the starters while it went, and what
    it wrote may name what was forgotten; a later call's claim stands, and that call keeps its
    own."""
    with transaction(database):
        database.execute(
            "UPDATE day_starters SET day = ?, user_key = ?, facts = ?, starters = ?,"
            " written_at = ?, preparing_at = NULL, failed_at = NULL, history_key = ?"
            " WHERE id = 1 AND preparing_at = ?",
            (
                basis.day,
                basis.user_key,
                json.dumps(list(basis.facts)),
                json.dumps(
                    {
                        "from_day": [asdict(one) for one in starters.from_day],
                        "to_try": [asdict(one) for one in starters.to_try],
                    }
                ),
                now,
                basis.history_key,
                claim,
            ),
        )


def forget_all(database: sqlite3.Connection) -> None:
    """Forget the starters, which name the people of the user's day: Forget everything. The next
    new chat asks for them again."""
    with transaction(database):
        database.execute("DELETE FROM day_starters")


FORGETTING = (
    Step(
        "day starters",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_all(forgetting.database),
    ),
)


def _items(value: object) -> list[dict[str, object]]:
    listed = cast(list[object], value) if isinstance(value, list) else []
    return [cast(dict[str, object], item) for item in listed if isinstance(item, dict)]


def _one_line(value: object) -> str:
    return " ".join(str(value or "").split())


def _new(words: str, seen: set[str]) -> bool:
    spoken = said(words)
    if not spoken or spoken in seen or is_card_word(words):
        return False
    seen.add(spoken)
    return True
