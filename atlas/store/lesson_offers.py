"""What the weekly Lessons review may offer the user on a card (`atlas.api.lessons_review`), with no
database, model or clock of its own: the model picks the offer and the cards it rests on; code
counts them (.scratch/proactivity-lessons/spec.md, Offers).

`judged` holds an offer the model answered to its bar and to the offers made before: none while
one still waits, none within a week of the last, never one the user answered before (its subject:
the lesson, the Allow rule, the user's line), and never one Atlas already brought that ended seen
and unanswered. Its bars:

- "Stop bringing these?" rests on a "Bring less or quietly" lesson and at least `STOP_AFTER` cards
  the user saw over at least `STOP_ACROSS`, none acted on or handled elsewhere.
- "Send these without asking?" rests on at least `SEND_AFTER` drafts to one person the user sent
  as Atlas wrote them, the newest `SEND_AFTER` they saw to that person all sent so, each one a send
  the floor would let go with no card (one person, no attachment, no file, no private-file link;
  `Draft.rule` is None otherwise), so an offer for money, a delete, an access change or a send to
  many is never made.
- "Still want these?" rests on a Preference or Standing check of the user's, word for word, and at
  least `STILL_AFTER` cards the user saw and left alone or dismissed as not useful, none acted on.

One offer comes from no review: "Bring you more?" (`eager`), made once ever as the engine starts
when the user never chose a level and a Preference asks only for more ("be more proactive"),
which the Eager level says; its yes sets Eager and takes those lines out. It waits behind another
offer on Needs you, as every offer does, but never holds back the review's offer of the week: it
rests on the user's own words, not on what they did with cards.

Which cards belong to a lesson or a line of the user's is the model's judgment; code never weighs
it. The offer's words are code's, from its counts."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from atlas.config_proactivity import Bringing
from atlas.memory.addressing import as_you
from atlas.memory.lessons import Lessons
from atlas.store.card_fates import Fate
from atlas.store.cards_log import ACTED_ON, Line
from atlas.store.lesson_rules import lesson_named

# The offers the review's model may answer.
type ReviewOffer = Literal["stop_bringing", "send_without_asking", "still_want"]
type OfferKind = Literal["stop_bringing", "send_without_asking", "still_want", "set_eager"]
# Where the user's yes writes, or what it takes out: the level for "set_eager".
type OfferChanges = Literal["preferences", "allow_automatically", "standing_checks", "level"]
# Why code made no offer of what the model answered.
type OfferRule = Literal[
    "one_waits",
    "one_this_week",
    "offered_before",
    "unknown_card",
    "unknown_line",
    "too_few_cards",
    "too_soon",
    "acted_on",
    "not_one_person",
    "edited_lately",
]
# What became of an offer made before: still on Needs you, answered by the user (their yes or
# their no), or ended at its time, seen or never seen.
type OfferState = Literal["waiting", "answered", "ended seen", "ended unseen"]

OFFERS: tuple[ReviewOffer, ...] = ("stop_bringing", "send_without_asking", "still_want")
STOP_AFTER = 6
STOP_ACROSS = timedelta(days=14)
SEND_AFTER = 8
STILL_AFTER = 10
# One offer a week at most.
EVERY = timedelta(days=7)

STOP_BRINGING = 'Stop bringing me cards like "{}".'
_LEFT: frozenset[Fate] = frozenset({"seen and left"})
_HANDLED: frozenset[Fate] = frozenset({"handled elsewhere"})
# A failure says nothing about the user.
_UNCOUNTED: frozenset[Fate] = frozenset({"failed", "never seen"})


@dataclass(frozen=True)
class Proposed:
    """The offer as the model answered it: `line` is the lesson ("stop_bringing") or the user's
    Preference or Standing check ("still_want"), "" for "send_without_asking"; `what` names the
    kind of card in a few words for the Preference ("CI failure mail from GitHub"); `cards` are
    short ids."""

    kind: ReviewOffer
    line: str
    what: str
    cards: tuple[str, ...]


@dataclass(frozen=True)
class Draft:
    """A draft card of the log as the review reads it beyond its line: the Allow rule that would
    send drafts like it to exactly its recipients with no card (`send_rules.send_rule`), None
    unless it reaches one person and the floor would let it go; whom and what it sends, in words
    ("Dana Lee", "email"); whether it went; and for a Slack message, the conversation it went
    to (`send_rules.conversation`), which two people of one name never share."""

    rule: str | None
    person: str
    noun: str
    went: bool
    conversation: str | None = None


@dataclass(frozen=True)
class Before:
    """An offer made before: its kind, its subject, when it was made and what became of it."""

    kind: OfferKind
    subject: str
    made_at: float
    state: OfferState


@dataclass(frozen=True)
class Offer:
    """An offer code stands behind. `said` leads its card: what Atlas noticed and what the yes
    does. `subject` is what it is about, which an offer answered before never repeats: the
    lesson, the Allow rule, the user's line, or the level. `change` is the exact words the yes
    writes to `changes` (a Preference, an Allow rule, the level's name), or takes out of it (the
    user's line). `lesson` is the lesson a "Stop bringing these?" yes takes out. `cards` are the
    real ids it rests on."""

    kind: OfferKind
    subject: str
    said: str
    change: str
    changes: OfferChanges
    lesson: str | None
    cards: tuple[str, ...]


@dataclass(frozen=True)
class Material:
    """What one review offers from: the shown cards by short id, the window's lines, the lessons,
    the user's Preferences and Standing checks, each draft of the window by card id, the offers
    made before, and now."""

    cards: Mapping[str, Line]
    lines: Sequence[Line]
    lessons: Lessons
    preferences: Sequence[str]
    checks: Sequence[str]
    drafts: Mapping[str, Draft]
    before: Sequence[Before]
    now: float


def held_back(before: Sequence[Before], now: float) -> OfferRule | None:
    """Why the review may make no offer now, whatever it would offer: one waits on Needs you, or
    the review made one within the week (the Eager offer is not the review's); None when it may."""
    if any(each.state == "waiting" for each in before):
        return "one_waits"
    if any(
        each.kind != "set_eager" and now - each.made_at < EVERY.total_seconds() for each in before
    ):
        return "one_this_week"
    return None


def eager(
    asked: Sequence[str], before: Sequence[Before], *, level: Bringing | None
) -> Offer | None:
    """The one-time "Bring you more?" offer for `asked`, the user's Preferences that ask only for
    more; None when there are none, the user chose a level (`level`, None when they never did),
    another offer waits, or it was ever made before, whatever became of it."""
    if not asked or level is not None:
        return None
    if any(each.state == "waiting" or each.kind == "set_eager" for each in before):
        return None
    quoted = " ".join(f'"{_sentence(as_you(line))}"' for line in asked)
    return Offer(
        kind="set_eager",
        subject="eager",
        said=f"You asked me: {quoted} Bring you more, on Eager?",
        change="Eager",
        changes="level",
        lesson=None,
        cards=(),
    )


def judged(material: Material, proposed: Proposed) -> Offer | OfferRule:
    """The offer code stands behind, or why it made none."""
    if (held := held_back(material.before, material.now)) is not None:
        return held
    if any(card not in material.cards for card in proposed.cards):
        return "unknown_card"
    cited = [material.cards[card] for card in dict.fromkeys(proposed.cards)]
    match proposed.kind:
        case "stop_bringing":
            offer = _stop(material, proposed, cited)
        case "send_without_asking":
            offer = _send(material, cited)
        case "still_want":
            offer = _still(material, proposed, cited)
    if isinstance(offer, str):
        return offer
    if any(_repeats(offer, each) for each in material.before):
        return "offered_before"
    return offer


def _repeats(offer: Offer, before: Before) -> bool:
    """Whether `before` was this offer, and it may not come again: the user answered it, or it was
    on their screen and they left it. One that ended never seen may."""
    same = before.kind == offer.kind and _key(before.subject) == _key(offer.subject)
    return same and before.state != "ended unseen"


def _stop(material: Material, proposed: Proposed, cited: list[Line]) -> Offer | OfferRule:
    lesson = lesson_named(material.lessons, proposed.line)
    what = proposed.what.strip().strip('"').rstrip(".")
    if lesson is None or lesson.section != "bring_less" or not what:
        return "unknown_line"
    if any(line.fate in ACTED_ON | _HANDLED for line in cited):
        return "acted_on"
    seen = _counted(cited)
    if len(seen) < STOP_AFTER:
        return "too_few_cards"
    if max(line.at for line in seen) - min(line.at for line in seen) < STOP_ACROSS.total_seconds():
        return "too_soon"
    weeks = int((max(line.at for line in seen) - min(line.at for line in seen)) // 604_800)
    return Offer(
        kind="stop_bringing",
        subject=lesson.words,
        said=(
            f"You left the last {len(seen)} cards of {what} alone over {weeks} weeks."
            " Stop bringing them?"
        ),
        change=STOP_BRINGING.format(what),
        changes="preferences",
        lesson=lesson.words,
        cards=_ids(seen),
    )


def _send(material: Material, cited: list[Line]) -> Offer | OfferRule:
    drafts = [material.drafts.get(line.card_id or "") for line in cited]
    rules = {(draft.rule, draft.conversation) if draft else (None, None) for draft in drafts}
    if len(rules) != 1 or (None, None) in rules:
        return "not_one_person"
    [(rule, where)] = rules
    if rule is None:
        return "not_one_person"
    sent = [
        line
        for line, draft in zip(cited, drafts, strict=True)
        if draft is not None and draft.went and line.fate == "acted as written"
    ]
    if len(sent) < SEND_AFTER:
        return "too_few_cards"
    to_them = [
        line
        for line in material.lines
        if line.seen_at is not None
        and line.fate not in _UNCOUNTED
        and (draft := material.drafts.get(line.card_id or "")) is not None
        and (draft.rule, draft.conversation) == (rule, where)
    ]
    newest = sorted(to_them, key=lambda line: line.at)[-SEND_AFTER:]
    if any(line.fate != "acted as written" for line in newest):
        return "edited_lately"
    first = next(draft for draft in drafts if draft is not None)
    nouns = f"{first.noun}s"
    return Offer(
        kind="send_without_asking",
        subject=rule,
        said=(
            f"You sent my last {len(newest)} {nouns} to {first.person} as I wrote them."
            f" Send {nouns} to {first.person} without asking me?"
        ),
        change=rule,
        changes="allow_automatically",
        lesson=None,
        cards=_ids(sent),
    )


def _still(material: Material, proposed: Proposed, cited: list[Line]) -> Offer | OfferRule:
    wanted = _key(proposed.line)
    preference = next((each for each in material.preferences if _key(each) == wanted), None)
    check = next((each for each in material.checks if _key(each) == wanted), None)
    line = preference or check
    if line is None:
        return "unknown_line"
    if any(each.fate in ACTED_ON | _HANDLED for each in cited):
        return "acted_on"
    left = [
        each
        for each in _counted(cited)
        if each.fate in _LEFT or (each.fate == "dismissed" and each.reason == "not_useful")
    ]
    if len(left) < STILL_AFTER:
        return "too_few_cards"
    return Offer(
        kind="still_want",
        subject=line,
        said=(
            f'You asked me: "{_sentence(line)}" You left the last {len(left)} cards it brought'
            " alone. Still want them, or take it out?"
        ),
        change=line,
        changes="preferences" if preference is not None else "standing_checks",
        lesson=None,
        cards=_ids(left),
    )


def _sentence(words: str) -> str:
    """`words` as a quoted sentence ends: with its own full stop, question or exclamation mark,
    else a full stop, so the quote is never followed by a second one."""
    return words if words.endswith((".", "?", "!")) else f"{words}."


def _counted(cited: Sequence[Line]) -> list[Line]:
    """The cited cards the user saw, a failure left out."""
    return [line for line in cited if line.seen_at is not None and line.fate not in _UNCOUNTED]


def _ids(lines: Sequence[Line]) -> tuple[str, ...]:
    return tuple(line.card_id for line in lines if line.card_id)


def _key(words: str) -> str:
    return " ".join(words.casefold().split()).strip('"').rstrip(". ")
