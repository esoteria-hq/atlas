"""What the weekly Lessons review (`atlas.api.lessons_review`) may write, with no database, model
or clock of its own: counting is code's and judging is the model's
(docs/adr/2026-11-19-lessons-are-atlass-own-file-under-the-users-preferences.md).

`prepare` reads the Cards log of the last 28 days into what the model is shown: every card's line
named by a short id (c1, c2, … oldest first) that maps back to the real line, the newest week
whole and older days while the text stays under 40,000 characters, and the lessons less those
unchecked for 35 days, which lapse. `judged` holds each edit the model answered to the cards it
cites: every one shown, none a card no lesson may rest on (a buyer's, money's, one on a watched
or due Open item: `never`, read by `lesson_bounds`), and enough of them seen for its section
(`BARS`); a line the user removed
comes back only on cards seen after the removal; at most three adds a run and one change a line.
It computes a kept line's record from those cards itself. It never weighs a lesson's wording or
how wide it is: that is the model's judgment, and the user's Remove is the correction."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, tzinfo
from typing import Literal

from atlas.memory.lessons import (
    LAPSES_AFTER_DAYS,
    Add,
    Change,
    Evidence,
    Lesson,
    Lessons,
    Remove,
    Replace,
    Section,
    says_again,
)
from atlas.memory.matching import find_unique_match
from atlas.store import cards_log, cards_log_view
from atlas.store.card_fates import Fate
from atlas.store.cards_log import ACTED_ON, Line

WINDOW = timedelta(days=28)
NEWEST_WHOLE = timedelta(days=7)
LOG_CHARS = 40_000
# Fewer seen cards than this in the window, and no miss, makes no model call.
FEWEST_SEEN = 5
LAPSED = f"no fresh evidence for {LAPSES_AFTER_DAYS} days"
MOST_ADDS = 3

type Op = Literal["add", "update", "remove"]
# Why code kept back one of the model's edits.
type Rule = Literal[
    "unknown_card",
    "unknown_line",
    "too_few_cards",
    "too_few_threads",
    "too_few_days",
    "acted_on",
    "removed_by_user",
    "too_many_adds",
    "changed_twice",
    "about_a_buyer",
    "about_money",
    "watched",
    "has_deadline",
]
# Why no lesson may rest on a card (`lesson_bounds`): the Decision model was sure its change is a
# buyer's or about money, or it is on an Open item the user asked Atlas to watch or with a deadline.
type Never = Literal["buyer", "money", "watched", "deadline"]
_NEVER: dict[Never, Rule] = {
    "buyer": "about_a_buyer",
    "money": "about_money",
    "watched": "watched",
    "deadline": "has_deadline",
}

# A failure says nothing about the user, so its card counts as if it was never seen.
_UNCOUNTED: frozenset[Fate] = frozenset({"failed"})
# The user dealt with it outside Atlas: the topic mattered.
_HANDLED: frozenset[Fate] = frozenset({"handled elsewhere"})


@dataclass(frozen=True)
class Bar:
    """What an add or update in a section rests on: at least `fewest` counted cards (seen, or seen
    and acted on), from `threads` threads on `days` days, none cited with a fate in `forbids`."""

    counts: Literal["seen", "acted"]
    fewest: int
    threads: int = 1
    days: int = 1
    forbids: frozenset[Fate] = frozenset()


# A "how to bring it" line can quieten a kind as a "bring less" one can, so it holds the same
# floor; only cards the user acted on may count for it, as how they use that kind.
BARS: dict[Section, Bar] = {
    "bring_less": Bar("seen", 4, threads=3, days=3, forbids=ACTED_ON | _HANDLED),
    "keep_bringing": Bar("acted", 3, threads=2),
    "how_to_bring": Bar("seen", 4, threads=3, days=3, forbids=_HANDLED),
}


@dataclass(frozen=True)
class Proposed:
    """One edit as the model answered it: for an update or remove, `line` names the lesson it
    changes; for an add or update, `words` are the new line (an update's "" keeps its words);
    `cards` are short ids."""

    op: Op
    section: Section | None
    line: str
    words: str
    cards: tuple[str, ...]
    why: str


@dataclass(frozen=True)
class Refused:
    proposed: Proposed
    reason: Rule


@dataclass(frozen=True)
class Material:
    """What one review reads of the Cards log and LESSONS.md."""

    # The shown Cards log: the newest week's number, the window's, then its lines.
    log: str
    # A shown line's short id to the real line.
    cards: Mapping[str, Line]
    # The file less its lapsed lines: what the model is shown and may edit.
    lessons: Lessons
    lapsed: tuple[Remove, ...]
    # The words the user took out, still standing (`lessons.removed_by_user`).
    removed: tuple[Change, ...]
    seen: int
    misses: int
    zone: tzinfo
    today: date
    # The cards no lesson may rest on, by their real id, with why (`lesson_bounds.never`).
    never: Mapping[str, Never] = field(default_factory=dict[str, Never])

    @property
    def worth_a_call(self) -> bool:
        return self.seen >= FEWEST_SEEN or self.misses > 0


@dataclass(frozen=True)
class Judged:
    kept: tuple[Add | Replace | Remove, ...]
    refused: tuple[Refused, ...]


def prepare(
    lines: Sequence[Line],
    file: Lessons,
    removed: Sequence[Change],
    *,
    zone: tzinfo,
    now: datetime,
    never: Mapping[str, Never] | None = None,
) -> Material:
    """The review's material from the window's `lines` (oldest first), the file and the user's
    standing Removes, as of `now`, and the cards no lesson may rest on (`never`)."""
    today = now.astimezone(zone).date()
    stale = [line for line in file.lines if line.lapsed(today)]
    named: list[Line] = []
    cards: dict[str, Line] = {}
    for line in lines:
        if line.card_id is None:
            named.append(line)
            continue
        short = f"c{len(cards) + 1}"
        cards[short] = line
        named.append(replace(line, card_id=short))
    shown = _fitted(named, now, zone)
    shown_ids = {line.card_id for line in shown if line.card_id}
    week = [line for line in lines if line.at >= (now - NEWEST_WHOLE).timestamp()]
    log = "\n".join(
        [
            "## The newest week",
            "",
            *cards_log_view.number_lines(cards_log.numbers(week, days=NEWEST_WHOLE.days)),
            "",
            cards_log_view.render(shown, cards_log.numbers(lines, days=WINDOW.days), zone),
        ]
    )
    return Material(
        log=log,
        cards={short: line for short, line in cards.items() if short in shown_ids},
        lessons=Lessons(tuple(line for line in file.lines if line not in stale)),
        lapsed=tuple(Remove(line.words, LAPSED) for line in stale),
        removed=tuple(removed),
        seen=sum(line.card is not None and line.seen_at is not None for line in lines),
        misses=sum(line.fate == "missed" for line in lines),
        zone=zone,
        today=today,
        never=dict(never or {}),
    )


def judged(material: Material, proposed: Sequence[Proposed]) -> Judged:
    """The edits code stands behind, in the model's order, their records counted here, and the
    rest with why."""
    kept: list[Add | Replace | Remove] = []
    refused: list[Refused] = []
    touched: set[str] = set()
    adds = 0
    for each in proposed:
        edit = _edit(material, each, touched, adds)
        if isinstance(edit, str):
            refused.append(Refused(each, edit))
            continue
        kept.append(edit)
        adds += isinstance(edit, Add)
        touched |= _keys(edit)
    return Judged(tuple(kept), tuple(refused))


def _edit(
    material: Material, each: Proposed, touched: set[str], adds: int
) -> Add | Replace | Remove | Rule:
    """The edit `each` becomes, or why code won't make it."""
    lesson: Lesson | None = None
    if each.op != "add":
        lesson = lesson_named(material.lessons, each.line)
        if lesson is None:
            return "unknown_line"
    if lesson is not None and each.op == "remove":
        return "changed_twice" if _key(lesson.words) in touched else Remove(lesson.words, each.why)
    section = each.section or (lesson.section if lesson else None)
    words = each.words or (lesson.words if lesson else "")
    if section is None or not words:
        return "unknown_line"
    if {_key(words), *([_key(lesson.words)] if lesson else [])} & touched:
        return "changed_twice"
    if any(card not in material.cards for card in each.cards):
        return "unknown_card"
    cited = [material.cards[card] for card in dict.fromkeys(each.cards)]
    if (barred := _barred(material, cited)) is not None:
        return _NEVER[barred]
    counted = [line for line in cited if line.seen_at is not None and line.fate not in _UNCOUNTED]
    if failed := _short_of(BARS[section], cited, counted, material.zone):
        return failed
    if _relearned(words, counted, material.removed):
        return "removed_by_user"
    if each.op == "add" and adds >= MOST_ADDS:
        return "too_many_adds"
    evidence = _evidence(counted, material.today, material.zone)
    if lesson is None:
        return Add(section, words, evidence, each.why)
    return Replace(lesson.words, section, words, evidence, each.why)


def _barred(material: Material, cited: Sequence[Line]) -> Never | None:
    """Why no lesson may rest on the first cited card it may never rest on; None when none."""
    for line in cited:
        why = material.never.get(line.card_id or "")
        if why is not None:
            return why
    return None


def _short_of(
    bar: Bar, cited: Sequence[Line], counted: Sequence[Line], zone: tzinfo
) -> Rule | None:
    """Where the cards fall short of `bar`; None when they hold it up."""
    if any(line.fate in bar.forbids for line in cited):
        return "acted_on"
    base = [line for line in counted if bar.counts == "seen" or line.fate in ACTED_ON]
    if len(base) < bar.fewest:
        return "too_few_cards"
    if len({_thread(line) for line in base}) < bar.threads:
        return "too_few_threads"
    if len({_day(line.at, zone) for line in base}) < bar.days:
        return "too_few_days"
    return None


def _relearned(words: str, counted: Sequence[Line], removed: Sequence[Change]) -> bool:
    """Whether `words` bring back a line the user removed, on its words or its topic, with a card
    seen before that removal."""
    for change in removed:
        if change.was is None:
            continue
        same = says_again(words, change.was.words)
        removed_at = change.at.timestamp()
        if same and any((line.seen_at or 0) <= removed_at for line in counted):
            return True
    return False


def _evidence(counted: Sequence[Line], today: date, zone: tzinfo) -> Evidence:
    return Evidence(
        since=min(_day(line.at, zone) for line in counted),
        checked=today,
        seen=len(counted),
        acted=sum(line.fate in ACTED_ON for line in counted),
        dismissed=sum(line.fate == "dismissed" for line in counted),
        cards=tuple(line.card_id for line in counted if line.card_id),
    )


def _fitted(lines: Sequence[Line], now: datetime, zone: tzinfo) -> list[Line]:
    """The newest week's lines, and as many of the older days' as the text has room for, newest
    first."""
    start = (now - NEWEST_WHOLE).timestamp()
    older = [line for line in lines if line.at < start]
    newest = [line for line in lines if line.at >= start]
    empty = cards_log.numbers([], days=WINDOW.days)

    def fits(count: int) -> bool:
        shown = older[len(older) - count :] + newest
        return len(cards_log_view.render(shown, empty, zone)) <= LOG_CHARS

    low, high = 0, len(older)
    while low < high:
        middle = (low + high + 1) // 2
        if fits(middle):
            low = middle
        else:
            high = middle - 1
    return older[len(older) - low :] + newest


def lesson_named(file: Lessons, line: str) -> Lesson | None:
    """The one lesson `line` names: its words, or as the model was shown it, with its bullet and
    its record ("- … (5 seen, 0 acted on, since Nov 3)"), which a model quotes back."""
    words = [lesson.words for lesson in file.lines]
    quoted = line.strip().removeprefix("- ").strip()
    for each in dict.fromkeys((quoted, _RECORD.sub("", quoted))):
        at, ambiguous = find_unique_match(words, each)
        if each and at is not None and not ambiguous:
            return file.lines[at]
    return None


# A line's record as `Lesson.in_words` shows it, at its end.
_RECORD = re.compile(r"\s*\([^()]*\bseen\b[^()]*\)\s*$")


def _keys(edit: Add | Replace | Remove) -> set[str]:
    if isinstance(edit, Add):
        return {_key(edit.words)}
    if isinstance(edit, Remove):
        return {_key(edit.line)}
    return {_key(edit.line), _key(edit.words)}


def _key(words: str) -> str:
    return " ".join(words.casefold().split()).rstrip(". ")


def _thread(line: Line) -> str:
    """What makes two cards one thread: the change's thread, else the Open item, else the card."""
    start = line.started
    if start.thread:
        return f"{start.app}:{start.thread}"
    return line.item or line.card_id or ""


def _day(at: float, zone: tzinfo) -> date:
    return datetime.fromtimestamp(at, zone).date()
