"""What a memory save learned, and the two reads of it: each line a save adds or rewrites becomes
a learning in the day's daily file (`atlas.memory.daily`) and ends with evidence pointing to it
(`atlas.memory.evidence`); `evidence_of` answers "why do you think that?" for one line, and
`search`, `RecallMemory`'s, finds learnings and the lines in Archived memory by their words."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from itertools import islice
from typing import Any

from atlas.memory import archive, daily, log
from atlas.memory.daily import Learned, Said
from atlas.memory.evidence import EARLIER_KEPT, Evidence, by_of, day_words, parse, said_words
from atlas.memory.files import path_of, read_raw
from atlas.memory.layout import RULES, Line, Target
from atlas.memory.matching import keyword_score, keywords
from atlas.memory.old_files import lines_of

type Logged = Sequence[tuple[str, str, str | None]]


def attach(
    target: Target, before: list[Line], after: list[Line], logged: Logged, said: Said | None
) -> tuple[list[Line], list[Learned]]:
    """`after` with each line the `logged` adds and replaces wrote pointing to a new learning
    from `said`, and those learnings; a replaced line's earlier learnings are kept, newest first.
    Without `said`, nothing was said to learn from: `after` as it is."""
    if said is None:
        return after, []
    lines, learned, done = list(after), list[Learned](), set[int]()
    for op, text, was in logged:
        if op not in ("add", "replace"):
            continue
        at = next((i for i, held in enumerate(lines) if held.text == text and i not in done), None)
        if at is None:
            continue
        prior = (
            # A line back from Archived memory carries the evidence it left with.
            next((held for held in before if held.text == was), lines[at])
            if op == "replace"
            else lines[at]
        )
        earlier = _learnings_of(prior)
        record = daily.recorded(text, target, lines[at].section, said) or daily.learned(
            text, target, lines[at].section, said
        )
        evidence = Evidence(
            on=said.at.date(),
            where=said.where,
            by=by_of(said.status),
            learning=record.id,
            message=said.message_id,
            earlier=tuple(id_ for id_ in dict.fromkeys(earlier) if id_ != record.id)[:EARLIER_KEPT],
            inferred=said.inferred,
            at=said.at,
        )
        lines[at] = replace(lines[at], evidence=evidence.text())
        learned.append(record)
        done.add(at)
    return lines, learned


def evidence_of(line: Line) -> dict[str, Any]:
    """Where and when `line` was learned, newest first: each learning's day, place, the user's
    words and the message's ids, read from the daily files."""
    evidence = parse(line.evidence)
    if evidence is None:
        return {
            "success": True,
            "line": line.text,
            "evidence": [],
            "note": (
                "Atlas has no record of when or where this was learned: it was saved before "
                "Atlas kept one. Say so rather than guessing."
            ),
        }
    ids = [evidence.learning, *evidence.earlier]
    found = daily.find(ids)
    shown = [_shown(found[id_]) for id_ in ids if id_ in found]
    if evidence.learning not in found:
        # The line still says when and where; the day's file no longer has the words.
        shown.insert(
            0,
            {
                "on": day_words(evidence.on),
                "where": said_words(
                    evidence.by, evidence.where, evidence.heard_from, inferred=evidence.inferred
                ),
                "words": None,
                "message_id": evidence.message,
            },
        )
    return {"success": True, "line": line.text, "evidence": shown}


def search(query: str, limit: int, *, forgotten: Callable[[str], bool]) -> list[dict[str, Any]]:
    """At most `limit` facts holding the query's distinctive words (a word starting one of
    theirs, case aside), the most words matched first, then the newest: every day's learnings,
    whose words they were learned from count too, then the lines in Archived memory (moved out of
    USER.md and MEMORY.md to make room, still true) that no learning stands for; a learning whose
    line was archived says so. When no fact shares a word (a short id, an acronym), the facts
    holding the query itself, case aside. A learning whose line memory once held and doesn't now
    (forgotten or corrected since) is marked `removed`: history, not memory. Never a heard
    learning the user hasn't kept (nothing in Heard reaches the model) or dismissed, nor a line
    the user took out with Remove and memory doesn't hold again (Undo puts it back), nor one
    whose words (or those it was learned from, or who said them) are `forgotten`, as the user's
    Forget would have taken out of the daily files (`daily.forget_holding`)."""
    moved = list(reversed(archive.held()))
    archived = {evidence.learning for each in moved if (evidence := parse(each.line.evidence))}
    archived_words: set[tuple[Target, str]] = {(each.target, each.line.text) for each in moved}
    removed = _removed_by_the_user()
    learned = [
        each
        for each in daily.newest_first()
        if each.said.status not in _NEVER_SEARCHED and (each.target, each.learning) not in removed
    ]
    gone = _no_longer_held()
    kept = {each.id for each in learned}
    found: list[tuple[str, Learned | archive.Archived]] = [
        *((f"{each.learning} {each.said.words}", each) for each in learned),
        *(
            (each.line.text, each)
            for each in moved
            if (evidence := parse(each.line.evidence)) is None or evidence.learning not in kept
        ),
    ]
    terms = keywords(query)
    scored = [
        (-score, order, fact)
        for order, (text, fact) in enumerate(found)
        if (score := keyword_score(terms, text))
    ]
    if not scored:
        needle = query.strip().casefold()
        scored = [
            (0, order, fact)
            for order, (text, fact) in enumerate(found)
            if needle in text.casefold()
        ]
    ranked = (fact for _, _, fact in sorted(scored, key=lambda s: s[:2]))
    best = list(islice((fact for fact in ranked if not _forgotten(fact, forgotten)), limit))
    return [
        _learned_fact(
            fact,
            archived=(in_archive := _stands(fact, archived, archived_words)),
            removed=fact.id in gone and not in_archive,
        )
        if isinstance(fact, Learned)
        else _archived_fact(fact)
        for fact in best
    ]


def _stands(fact: Learned, ids: set[str], words: set[tuple[Target, str]]) -> bool:
    """Whether a line still says `fact`: the one its learning wrote, or one with its words."""
    return fact.id in ids or (fact.target, fact.learning) in words


def _forgotten(fact: Learned | archive.Archived, forgotten: Callable[[str], bool]) -> bool:
    if isinstance(fact, archive.Archived):
        return forgotten(fact.line.text)
    said = fact.said
    return any(forgotten(words) for words in (fact.learning, said.words, said.heard_from or ""))


# A heard learning not yet kept is never searched, and one the user dismissed never will be.
_NEVER_SEARCHED = frozenset({"heard", "dismissed"})


def _no_longer_held() -> set[str]:
    """Each learning memory once held a line of (its log names it) that no line says now: its
    line was taken out, or corrected to other words. A line names the learnings of the values it
    replaced (`earlier`), which doesn't make them what it says."""
    held = _held()
    current = {evidence.learning for _, line in held if (evidence := parse(line.evidence))}
    words = {(target, line.text) for target, line in held}
    return {
        each.learning
        for each in log.read() or []
        if each.learning is not None
        and each.learning not in current
        and (each.target, each.text) not in words
    }


def _learned_fact(learned: Learned, *, archived: bool, removed: bool = False) -> dict[str, Any]:
    said = learned.said
    return {
        "fact": learned.learning,
        "date": day_words(said.at.date()),
        "at": f"{said.at:%H:%M}",
        "file": path_of(learned.target).name,
        "section": RULES[learned.section].title,
        "learned": said_words(
            by_of(said.status), said.where, said.heard_from, inferred=said.inferred
        ),
        "words": said.words,
        "message_id": said.message_id,
        "session_id": said.session_id,
        **({"archived": True} if archived else {}),
        **({"removed": True} if removed else {}),
    }


def _archived_fact(moved: archive.Archived) -> dict[str, Any]:
    evidence = parse(moved.line.evidence)
    return {
        "fact": moved.line.text,
        "date": None if evidence is None else day_words(evidence.on),
        "file": path_of(moved.target).name,
        "section": RULES[moved.line.section].title,
        "learned": None
        if evidence is None
        else said_words(
            evidence.by, evidence.where, evidence.heard_from, inferred=evidence.inferred
        ),
        "archived": True,
    }


def _learnings_of(line: Line | None) -> list[str]:
    evidence = None if line is None else parse(line.evidence)
    return [] if evidence is None else [evidence.learning, *evidence.earlier]


def committed() -> set[str]:
    """Learning ids a memory file or the change log proves were written.
    A daily record alone may precede an interrupted write. A logged id remains complete after
    a later removal or replacement. The caller holds the memory writer's lock."""
    return {id_ for _, line in _held() for id_ in _learnings_of(line)} | {
        each.learning for each in log.read() or [] if each.learning is not None
    }


def _held() -> list[tuple[Target, Line]]:
    """Every line USER.md and MEMORY.md hold now, with its file."""
    targets: tuple[Target, ...] = ("user", "memory")
    return [
        (target, line)
        for target in targets
        for line in lines_of(target, read_raw(path_of(target)) or "")
    ]


def _removed_by_the_user() -> set[tuple[Target, str]]:
    """Each line the user took out with Remove on What Atlas knows (logged as `forgotten`) that
    its file doesn't hold again, by its file and words."""
    removed: set[tuple[Target, str]] = {
        (each.target, each.text)
        for each in log.read() or []
        if each.op == "remove" and each.source == "forgotten"
    }
    return removed - {(target, line.text) for target, line in _held()}


def _shown(learned: Learned) -> dict[str, Any]:
    said = learned.said
    return {
        "on": day_words(said.at.date()),
        "at": f"{said.at:%H:%M}",
        "where": said_words(
            by_of(said.status), said.where, said.heard_from, inferred=said.inferred
        ),
        "words": said.words,
        "message_id": said.message_id,
        "session_id": said.session_id,
        "learning_id": learned.id,
    }
