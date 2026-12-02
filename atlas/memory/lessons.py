"""LESSONS.md: what Atlas noticed from what the user did with the cards it brought unasked, and its
one writer (.scratch/proactivity-lessons/spec.md, LESSONS.md). Three sections in a fixed order,
one lesson a line, each line's evidence in an HTML comment at its end (since, checked, seen, acted
on, dismissed, the cards it rests on, who last wrote it), shown in words wherever it is read. The
file is the record; its change log (`memories/lessons.jsonl`) keeps every add, update, remove and
undo with the words before, so Undo puts a line back exactly and the Lessons review knows what the
user removed.

Every write goes through `edit` or `undo`, under the file's own lock, all of a batch or none: a
line's words are one line of at most 200 characters, no heading or comment, no threat, no
credential and on no topic the user forgot, and new words read right both to the model, about
"the user", and on the page, where "the user" is shown as "you" (`addressing.as_you`); no two
lines say the same words, so a line's words are its address in the file, the log, Undo and
Forget; the lines take at most 3,000 characters, counted
as memory's cap is, and a write past it is refused "full" unless it frees room, never dropped;
only the review adds a line or gives one evidence, and the user corrects or removes. Each change is
in the log before the file holds it: a user's Remove the log lost would let the review learn the
line again. Forget's purge, holding memory's snapshot lock, takes the words out here too
(`forget_holding`), and Forget everything empties the file and deletes its log and copies."""

import json
import logging
import re
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Literal, cast, get_args

from atlas import paths
from atlas.forgotten_topics import topic_of
from atlas.memory.addressing import as_you
from atlas.memory.credentials import holds_a_credential
from atlas.memory.files import append_records, file_lock, read_raw, records, write_file
from atlas.memory.matching import find_unique_match
from atlas.memory.threats import first_threat_message

logger = logging.getLogger(__name__)

type Section = Literal["bring_less", "keep_bringing", "how_to_bring"]
# Who wrote a line or made a change: the Lessons review, Atlas in the user's chat at their word
# (`UpdateLessons`), the user on the page, or the user's yes on a Lessons offer
# (`approvals.lesson_offers`), which takes a lesson out once they made it their rule.
type By = Literal["review", "chat", "page", "offer"]
type Operation = Literal["add", "update", "remove", "undo"]
# Why an edit or an Undo wasn't made; nothing was written.
type Refusal = Literal[
    "unreadable",
    "outside",
    "layout",
    "blocked",
    "credential",
    "forgotten",
    "full",
    "unknown_section",
    "not_found",
    "ambiguous",
    "duplicate",
    "review_only",
    "not_undoable",
    "changed",
    "voice",
    "removed",
]

SECTIONS: dict[Section, str] = {
    "bring_less": "Bring less or quietly",
    "keep_bringing": "Keep bringing",
    "how_to_bring": "How to bring it",
}
CAP = 3_000
MOST_WORDS = 200
LAPSES_AFTER_DAYS = 35
_BY: tuple[By, ...] = get_args(By.__value__)
# An instruction that brings the user something reads on the page as one to Atlas in the user's
# own voice ("Bring you drafted replies rarely"), as a live review wrote it.
_BRINGS_THE_USER = re.compile(
    r"\b(?:bring|show|send|give|tell|offer|hand|surface)(?:s|ing)?\s+the\s+user\b(?!['’]s)",
    re.IGNORECASE,
)
# "They" left on the page beside "you": `as_you` turns only one it can tell is the user.
_THEY = frozenset(
    {"they", "their", "theirs", "themselves", "themself", "they're", "they've", "they'll", "they'd"}
)
_WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
VOICE = (
    'Word a lesson to read the same about "the user" and, on the page, to them as "you": what '
    'the user does ("The user leaves CI failure mail from GitHub alone.") or the kind of card '
    'first, then how to bring it ("Podcast guest invitations: bring them quietly; the user left '
    'all five."). Never "Bring the user ...", and say "the user" each time, never "they" or '
    '"their" for them.'
)
_TITLE = "# LESSONS.md"
_GUIDANCE = (
    "<!-- What Atlas noticed from what the user did with the cards it brought unasked. The "
    "user's settings, Preferences and Standing checks outrank every line. One lesson a line. -->"
)
_LINE = re.compile(r"^[-*]\s+(?P<words>.+?)\s*<!--(?P<evidence>.*?)-->\s*$")
_HEADING = re.compile(r"^##\s+(.+?)\s*$")
_CARD_ID = re.compile(r"^[A-Za-z0-9_.-]+$")


@dataclass(frozen=True)
class Evidence:
    """What a lesson rests on: the first day of its evidence, the day the review last checked it,
    how many of its cards the user saw, acted on and dismissed, and those cards' ids. Raises
    ValueError when it can't be true (checked before since, a negative count, more acted on or
    dismissed than seen, an id that isn't one)."""

    since: date
    checked: date
    seen: int
    acted: int
    dismissed: int
    cards: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.since > self.checked:
            raise ValueError("A lesson's evidence can't start after it was last checked.")
        if min(self.seen, self.acted, self.dismissed) < 0:
            raise ValueError("A lesson's counts can't be negative.")
        if self.acted > self.seen or self.dismissed > self.seen:
            raise ValueError("A lesson can't count more cards acted on or dismissed than seen.")
        if not all(_CARD_ID.match(card) for card in self.cards):
            raise ValueError("A lesson's cards are named by their ids.")

    def words(self) -> str:
        """The record in words, ids left out: "5 seen, 0 acted on, 2 dismissed, since Nov 3"."""
        said = [f"{self.seen} seen", f"{self.acted} acted on"]
        if self.dismissed:
            said.append(f"{self.dismissed} dismissed")
        year = "" if self.since.year == self.checked.year else f", {self.since.year}"
        return ", ".join(said) + f", since {self.since:%b} {self.since.day}{year}"


@dataclass(frozen=True)
class Lesson:
    """One line: its section, its words (one sentence about "the user"), its evidence, and who
    last wrote it (chat or page: the user corrected its words)."""

    section: Section
    words: str
    evidence: Evidence
    by: By = "review"

    def lapsed(self, today: date) -> bool:
        """Whether `today` is 35 days past its last check: runs no longer read it, and the next
        review removes it."""
        return (today - self.evidence.checked).days >= LAPSES_AFTER_DAYS

    def in_words(self) -> str:
        """The line as the model and the user read it: its evidence in words, no ids."""
        worded = "; worded by the user" if self.by != "review" else ""
        return f"- {self.words} ({self.evidence.words()}{worded})"


@dataclass(frozen=True)
class Lessons:
    """The file as read: its lines in section order, each section's in the file's order."""

    lines: tuple[Lesson, ...] = ()

    def in_section(self, section: Section) -> tuple[Lesson, ...]:
        return tuple(line for line in self.lines if line.section == section)

    @property
    def used(self) -> int:
        """How many of the 3,000 characters the lines take: what they add to the empty template,
        evidence left out."""
        return len(_render(self.lines, evidence=False)) - len(_render((), evidence=False))

    def in_words(self) -> str:
        """The three sections as the model and the user read them, each line's evidence in
        words; "" with no line."""
        if not self.lines:
            return ""
        out: list[str] = []
        for section, heading in SECTIONS.items():
            out += [f"## {heading}", *(line.in_words() for line in self.in_section(section))]
        return "\n".join(out)


@dataclass(frozen=True)
class Add:
    """A new lesson at the end of its section (a key or its heading). The review only."""

    section: str
    words: str
    evidence: Evidence
    why: str


@dataclass(frozen=True)
class Replace:
    """The line `line` (its words, or a part only it holds) becomes a new lesson: in its place
    when the section is the same, else at the end of the new one. The review only."""

    line: str
    section: str
    words: str
    evidence: Evidence
    why: str


@dataclass(frozen=True)
class Correct:
    """The line `line` says `words` instead, in its place, its evidence kept."""

    line: str
    words: str
    why: str = ""


@dataclass(frozen=True)
class Remove:
    """The line `line` taken out."""

    line: str
    why: str = ""


type Edit = Add | Replace | Correct | Remove


class LessonsRefused(Exception):
    """An edit or Undo that wasn't made; nothing was written. `message` says it in words the model
    or the page can show, naming what to do instead; `edit` is the index of the refused edit."""

    def __init__(self, reason: Refusal, message: str, *, edit: int | None = None) -> None:
        super().__init__(message)
        self.reason: Refusal = reason
        self.message = message
        self.edit = edit


@dataclass(frozen=True)
class Change:
    """One change as the log holds it: the line after (`line`, None after a remove) and before
    (`was`, None before an add), who made it and why, the change an Undo undid, and where a
    removed line stood (`index` in its section, `below` the words of the line above it)."""

    id: str
    at: datetime
    op: Operation
    line: Lesson | None
    was: Lesson | None
    by: By
    why: str
    undoes: str | None = None
    index: int | None = None
    below: str | None = None


def read() -> Lessons:
    """The file now; empty when it doesn't exist. Raises LessonsRefused ("unreadable", or
    "outside" for text the layout can't place)."""
    raw = read_raw(paths.lessons_file())
    if raw is None:
        raise LessonsRefused("unreadable", "LESSONS.md can't be read.")
    lines, outside = _parse(raw)
    if outside:
        raise LessonsRefused("outside", "LESSONS.md holds text outside its lessons: " + outside[0])
    return Lessons(lines)


def live(today: date) -> Lessons:
    """The lines runs of Atlas's own work read and act on: the file less those lapsed by `today`
    though no review has removed them yet; none when the file is missing or can't be read."""
    try:
        file = read()
    except LessonsRefused as refused:
        logger.warning("LESSONS.md left out of the run: %s", refused.message)
        return Lessons(())
    return Lessons(tuple(line for line in file.lines if not line.lapsed(today)))


def prompt_block(today: date) -> str:
    """The lessons as a run of Atlas's own work reads them (`live`, `Lessons.in_words`); "" when
    none is left or the file is missing or can't be read."""
    return live(today).in_words()


def edit(
    edits: Sequence[Edit], *, by: By, now: datetime, forgotten: Callable[[str], bool]
) -> Lessons:
    """Make `edits` in order, all or none, under the file's lock, and return the file as it now
    reads. An edit the file already shows (the same line added again, a line corrected to its own
    words) is no change and logs nothing, so a review run again ends the same. The review's edits
    are as of `now`, when it read the file: one whose words say again what the user took out
    after that is refused "removed", so a Remove made while it thought stands. Raises
    LessonsRefused, having written nothing but a copy of text outside the layout."""
    with file_lock(paths.lessons_file()):
        before = _read_locked(now)
        lines = list(before.lines)
        since = _taken_out_after(now) if by == "review" else []
        changes: list[Change] = []
        for index, each in enumerate(edits):
            try:
                change = _apply(lines, each, by, now, forgotten)
                if change and change.line:
                    _not_taken_out(change.line.words, since)
            except LessonsRefused as refused:
                raise LessonsRefused(refused.reason, refused.message, edit=index) from None
            if change is not None:
                changes.append(change)
        return _commit(before, lines, changes)


def undo(change_id: str, *, by: By, now: datetime, forgotten: Callable[[str], bool]) -> Lessons:
    """Put back what `change_id` changed, under the file's lock: an add's line taken out, an
    update's earlier line in its place, a removed line where it stood (below the line it sat
    under, else at its place in its section). A line the review removed comes back checked as of
    `now`: the user's word that it holds is fresh evidence, so it doesn't lapse again. Refused
    "not_undoable" for no such change, an Undo or one undone already, "changed" when the file no
    longer holds what the change left, "forgotten" when the words put back are on a topic the user
    has since forgotten."""
    with file_lock(paths.lessons_file()):
        before = _read_locked(now)
        log = _log()
        change = next((each for each in log if each.id == change_id), None)
        if change is None or change.op == "undo" or any(c.undoes == change_id for c in log):
            raise LessonsRefused("not_undoable", "That change can't be undone.")
        lines = list(before.lines)
        at = _at(lines, change.line.words) if change.line else None
        if change.line is not None and at is None:
            raise LessonsRefused("changed", "That line has changed since; nothing was undone.")
        if change.was is not None:
            if forgotten(change.was.words):
                raise LessonsRefused("forgotten", "The user had Atlas forget those words.")
            if _at(lines, change.was.words) not in (None, at):
                raise LessonsRefused("changed", "That line is back already; nothing was undone.")
        if change.op == "add" and at is not None:
            lines.pop(at)
        elif change.op == "update" and at is not None and change.was is not None:
            lines[at] = change.was
        back = change.was
        if change.op == "remove" and back is not None:
            if change.by == "review":
                checked = max(back.evidence.checked, now.date())
                back = replace(back, evidence=replace(back.evidence, checked=checked))
            lines.insert(_place(lines, back.section, change.below, change.index), back)
        undone = Change(_id(), now, "undo", back, change.line, by, "", undoes=change.id)
        return _commit(before, lines, [undone])


def history(since: datetime | None = None) -> list[Change]:
    """Every change at or after `since` (all when None), oldest first; a torn record and one
    Forget emptied are left out."""
    return [change for change in _log() if since is None or change.at >= since]


def removed_by_user() -> list[Change]:
    """The user's changes that took a line's words out (in chat, on the page or by an offer's
    yes: a Remove, a correction, whose words before go, or an Undo of the review's add or update)
    still standing, oldest first: not undone, and no line of those words added or put back since.
    Each `was` is the line as taken out, its evidence with it, and `at` when; the review adds it
    again only on cards from after."""
    log = _log()
    undone = {change.undoes for change in log if change.undoes}
    standing: list[Change] = []
    for i, change in enumerate(log):
        if change.by == "review" or change.id in undone or change.was is None:
            continue
        removed = _key(change.was.words)
        if change.line is not None and _key(change.line.words) == removed:
            continue
        back = any(
            later.line is not None and _key(later.line.words) == removed for later in log[i + 1 :]
        )
        if not back:
            standing.append(change)
    return standing


def says_again(words: str, was: str) -> bool:
    """Whether `words` bring back a line that said `was`: its words, or its topic either way."""
    return _key(was) == _key(words) or topic_of(was).holds(words) or topic_of(words).holds(was)


def forget_holding(holds: Callable[[str], bool]) -> None:
    """Take every line whose words `holds` out of the file, out of its `.bak` copies and out of
    the log, whose records about them keep only that something was forgotten. Called by
    `memory.forget.purge` alone, under memory's snapshot lock. Raises OSError or RuntimeError
    when a store can't be rewritten, having changed the file before the log."""
    path = paths.lessons_file()
    with file_lock(path):
        raw = read_raw(path)
        if raw is not None:
            lines, outside = _parse(raw)
            kept = [line for line in lines if not holds(line.words)]
            if len(kept) != len(lines) or any(holds(text) for text in outside):
                write_file(path, _render(kept) + "".join(f"{t}\n" for t in outside if not holds(t)))
        for copy in _copies():
            text = copy.read_text(encoding="utf-8", errors="replace").split("\n")
            kept_text = [t for t in text if not holds(_words_of(t))]
            if len(kept_text) != len(text):
                write_file(copy, "\n".join(kept_text))
        _forget_in_log(holds)


def holding(holds: Callable[[str], bool]) -> bool:
    """Whether the file, its copies or its log still hold words `holds`, or can't be read to say
    they don't."""
    with file_lock(paths.lessons_file()):
        raw = read_raw(paths.lessons_file())
        log_raw = read_raw(paths.lessons_log_file())
        if raw is None or log_raw is None:
            return True
        lines, outside = _parse(raw)
        texts = [line.words for line in lines] + outside
        for copy in _copies():
            texts += [_words_of(t) for t in copy.read_text("utf-8", errors="replace").split("\n")]
        for record in records(log_raw):
            texts += [str(v) for k, v in _fields(record).items() if k in _WORDED]
        return any(holds(text) for text in texts if text.strip())


def forget_all() -> bool:
    """Forget everything: the file emptied to its template, its log and copies deleted. True when
    it held a line. Raises RuntimeError, having changed nothing, when it can't be read."""
    path = paths.lessons_file()
    with file_lock(path):
        raw = read_raw(path)
        if raw is None:
            raise RuntimeError("LESSONS.md can't be read, so it wasn't emptied")
        lines, outside = _parse(raw)
        if raw:
            write_file(path, _render(()))
        for copy in _copies():
            copy.unlink(missing_ok=True)
        paths.lessons_log_file().unlink(missing_ok=True)
        return bool(lines or outside)


def _read_locked(now: datetime) -> Lessons:
    """The file, read under its lock for a write. Text outside the layout is copied aside first
    (`LESSONS.md.bak.<time>`), so Forget finds it, and the write refused."""
    path = paths.lessons_file()
    raw = read_raw(path)
    if raw is None:
        raise LessonsRefused("unreadable", "LESSONS.md can't be read, so nothing was changed.")
    lines, outside = _parse(raw)
    if outside:
        write_file(path.with_name(f"{path.name}.bak.{now:%Y%m%dT%H%M%S}"), raw)
        raise LessonsRefused("outside", "LESSONS.md holds text outside its lessons: " + outside[0])
    return Lessons(lines)


def _apply(
    lines: list[Lesson], each: Edit, by: By, now: datetime, forgotten: Callable[[str], bool]
) -> Change | None:
    """Make one edit on `lines`, saying what changed; None when the file already shows it."""
    if isinstance(each, Add | Replace) and by != "review":
        raise LessonsRefused("review_only", "Only the weekly review adds a lesson.")
    _check_why(each.why)
    if isinstance(each, Remove):
        at = _addressed(lines, each.line)
        removed = lines.pop(at)
        same = [i for i, line in enumerate(lines[:at]) if line.section == removed.section]
        below = lines[same[-1]].words if same else None
        return Change(
            _id(), now, "remove", None, removed, by, each.why, index=len(same), below=below
        )
    if isinstance(each, Add):
        new = Lesson(_section(each.section), _checked(each.words, forgotten), each.evidence, by)
        if new in lines:
            return None
        _unique(lines, new.words, None)
        lines.insert(_place(lines, new.section, None, None), new)
        return Change(_id(), now, "add", new, None, by, each.why)
    at = _addressed(lines, each.line)
    was = lines[at]
    if isinstance(each, Correct):
        new = replace(was, words=_checked(each.words, forgotten, was.words), by=by)
    else:
        words = _checked(each.words, forgotten, was.words)
        new = Lesson(_section(each.section), words, each.evidence, by)
    if new == was:
        return None
    _unique(lines, new.words, at)
    if new.section == was.section:
        lines[at] = new
    else:
        lines.pop(at)
        lines.insert(_place(lines, new.section, None, None), new)
    return Change(_id(), now, "update", new, was, by, each.why)


def _commit(before: Lessons, lines: list[Lesson], changes: list[Change]) -> Lessons:
    """Write `changes` to the log, waiting for the disk, then the file; nothing when none."""
    after = Lessons(_ordered(lines))
    if not changes:
        return before
    if after.used > CAP and after.used > before.used:
        raise LessonsRefused(
            "full",
            f"LESSONS.md would pass its {CAP:,} characters: merge or remove lines to make room.",
        )
    try:
        append_records(
            paths.lessons_log_file(),
            "".join(json.dumps(_record(c), ensure_ascii=False) + "\n" for c in changes),
            synced=True,
        )
    except OSError as error:
        raise LessonsRefused("unreadable", "The lessons' log can't be written.") from error
    write_file(paths.lessons_file(), _render(after.lines))
    return after


def _checked(words: str, forgotten: Callable[[str], bool], was: str | None = None) -> str:
    """`words` as a line may say them, or the refusal; words a line holds already (`was`) keep
    their place though they wouldn't be written today."""
    words = words.strip()
    if not words or words.splitlines() != [words]:
        raise LessonsRefused("layout", "A lesson is one sentence on one line.")
    if words.startswith("#") or "<!--" in words or "-->" in words:
        raise LessonsRefused("layout", "A lesson can't be a heading or hold an HTML comment.")
    if len(words) > MOST_WORDS:
        raise LessonsRefused("layout", f"A lesson is at most {MOST_WORDS} characters.")
    if threat := first_threat_message(words):
        raise LessonsRefused("blocked", threat)
    if holds_a_credential(words):
        raise LessonsRefused("credential", "A lesson can't hold a credential.")
    if forgotten(words):
        raise LessonsRefused("forgotten", "The user had Atlas forget that; it isn't learned again.")
    if words != was and not _reads_as_you(words):
        raise LessonsRefused("voice", VOICE)
    return words


def _reads_as_you(words: str) -> bool:
    """Whether the page, saying the line to the user, says "you" for them and nothing else."""
    if _BRINGS_THE_USER.search(words):
        return False
    shown = as_you(words)
    return shown == words or not any(
        word.casefold().replace("’", "'") in _THEY for word in _WORD.findall(shown)
    )


def _taken_out_after(now: datetime) -> list[str]:
    return [change.was.words for change in removed_by_user() if change.was and change.at > now]


def _not_taken_out(words: str, taken_out: Sequence[str]) -> None:
    if any(says_again(words, was) for was in taken_out):
        raise LessonsRefused("removed", "The user took that line out; it isn't learned again.")


def _check_why(why: str) -> None:
    if first_threat_message(why) or holds_a_credential(why) or len(why) > 1000:
        raise LessonsRefused("blocked", "Say why in a plain sentence, with no credential.")


def _section(name: str) -> Section:
    wanted = name.strip().replace("_", " ").casefold()
    for key, heading in SECTIONS.items():
        if wanted in (key.replace("_", " "), heading.casefold()):
            return key
    named = ", ".join(f"'{heading}'" for heading in SECTIONS.values())
    raise LessonsRefused("unknown_section", f"No section '{name}'. Use one of: {named}.")


def _addressed(lines: list[Lesson], line: str) -> int:
    """The index of the one line `line` names, or the refusal."""
    at, ambiguous = find_unique_match([each.words for each in lines], line.strip())
    if ambiguous:
        raise LessonsRefused("ambiguous", "Those words are in several lessons; quote one whole.")
    if at is None or not line.strip():
        raise LessonsRefused("not_found", "No lesson says that; read the lessons again first.")
    return at


def _unique(lines: list[Lesson], words: str, but: int | None) -> None:
    if any(_key(line.words) == _key(words) for i, line in enumerate(lines) if i != but):
        raise LessonsRefused("duplicate", "Another lesson already says that.")


def _at(lines: list[Lesson], words: str) -> int | None:
    return next((i for i, line in enumerate(lines) if _key(line.words) == _key(words)), None)


def _place(lines: list[Lesson], section: Section, below: str | None, index: int | None) -> int:
    """Where a line goes in `section`: under the line saying `below` while it is there, else at
    `index` in the section, else at the section's end."""
    same = [i for i, line in enumerate(lines) if line.section == section]
    if below is not None and (above := _at(lines, below)) is not None and above in same:
        return above + 1
    if below is None and index == 0:
        return same[0] if same else _section_end(lines, section)
    if index is not None and index < len(same):
        return same[index]
    return same[-1] + 1 if same else _section_end(lines, section)


def _section_end(lines: list[Lesson], section: Section) -> int:
    order = list(SECTIONS)
    return sum(1 for line in lines if order.index(line.section) <= order.index(section))


def _ordered(lines: list[Lesson]) -> tuple[Lesson, ...]:
    order = list(SECTIONS)
    return tuple(sorted(lines, key=lambda line: order.index(line.section)))


def _key(words: str) -> str:
    """A line's words as two lines are compared: case, spacing and end stop aside."""
    return " ".join(words.casefold().split()).rstrip(". ")


def _render(lines: Sequence[Lesson], *, evidence: bool = True) -> str:
    out = [_TITLE, _GUIDANCE]
    for section, heading in SECTIONS.items():
        out.append(f"## {heading}")
        for line in lines:
            if line.section == section:
                comment = f" <!-- {_evidence_text(line)} -->" if evidence else ""
                out.append(f"- {line.words}{comment}")
    return "\n".join(out) + "\n"


def _parse(raw: str) -> tuple[tuple[Lesson, ...], list[str]]:
    """The file's lessons, and its lines the layout can't place."""
    by_heading: dict[str, Section] = {h.casefold(): key for key, h in SECTIONS.items()}
    lines: list[Lesson] = []
    outside: list[str] = []
    section: Section | None = None
    for text in raw.splitlines():
        stripped = text.strip()
        if not stripped or stripped in (_TITLE, _GUIDANCE):
            continue
        if heading := _HEADING.match(stripped):
            section = by_heading.get(heading.group(1).casefold())
            if section is None:
                outside.append(text)
            continue
        found = _LINE.match(stripped)
        lesson = _lesson(section, found["words"], found["evidence"]) if section and found else None
        if lesson is None:
            outside.append(text)
        else:
            lines.append(lesson)
    return _ordered(lines), outside


def _lesson(section: Section, words: str, comment: str) -> Lesson | None:
    fields: dict[str, str] = {}
    for part in comment.split():
        key, _, value = part.partition("=")
        fields[key] = value
    try:
        evidence = Evidence(
            date.fromisoformat(fields["since"]),
            date.fromisoformat(fields["checked"]),
            int(fields["seen"]),
            int(fields["acted"]),
            int(fields.get("dismissed", "0")),
            tuple(card for card in fields.get("cards", "").split(",") if card),
        )
    except (KeyError, ValueError):
        return None
    by = fields.get("by", "review")
    return Lesson(section, words.strip(), evidence, by) if by in _BY else None


def _evidence_text(line: Lesson) -> str:
    e = line.evidence
    return (
        f"since={e.since.isoformat()} checked={e.checked.isoformat()} seen={e.seen} "
        f"acted={e.acted} dismissed={e.dismissed} cards={','.join(e.cards)} by={line.by}"
    )


def _words_of(written: str) -> str:
    """A written line's words, its bullet and evidence aside."""
    found = _LINE.match(written.strip())
    return found["words"] if found else written


def _copies() -> list[Path]:
    """The copies kept of the file when a write found text outside its layout."""
    path = paths.lessons_file()
    return sorted(path.parent.glob(f"{path.name}.bak.*"))


# A log record's fields that hold a line's words, which Forget matches.
_WORDED = ("line", "was", "why")


def _record(change: Change) -> dict[str, object]:
    def side(line: Lesson | None) -> tuple[str | None, str | None, str | None]:
        if line is None:
            return None, None, None
        return line.section, line.words, _evidence_text(line)

    section, words, evidence = side(change.line)
    was_section, was, was_evidence = side(change.was)
    return {
        "id": change.id,
        "at": change.at.isoformat(),
        "op": change.op,
        "section": section,
        "line": words,
        "evidence": evidence,
        "was_section": was_section,
        "was": was,
        "was_evidence": was_evidence,
        "by": change.by,
        "why": change.why,
        "undoes": change.undoes,
        "index": change.index,
        "below": change.below,
    }


def _fields(record: str) -> dict[str, object]:
    try:
        data: object = json.loads(record)
    except ValueError:
        return {}
    return cast(dict[str, object], data) if isinstance(data, dict) else {}


def _log() -> list[Change]:
    raw = read_raw(paths.lessons_log_file())
    if raw is None:
        raise LessonsRefused("unreadable", "The lessons' log can't be read.")
    return [change for record in records(raw) if (change := _change(_fields(record)))]


def _change(fields: dict[str, object]) -> Change | None:
    def side(words: str, section: str, evidence: str) -> Lesson | None:
        if not isinstance(fields.get(words), str) or fields.get(section) not in SECTIONS:
            return None
        return _lesson(
            cast(Section, fields[section]), str(fields[words]), str(fields.get(evidence) or "")
        )

    try:
        return Change(
            str(fields["id"]),
            datetime.fromisoformat(str(fields["at"])),
            cast(Operation, fields["op"]),
            side("line", "section", "evidence"),
            side("was", "was_section", "was_evidence"),
            cast(By, fields["by"]),
            str(fields.get("why") or ""),
            cast(str | None, fields.get("undoes")),
            cast(int | None, fields.get("index")),
            cast(str | None, fields.get("below")),
        )
    except (KeyError, ValueError):
        return None


def _forget_in_log(holds: Callable[[str], bool]) -> None:
    """Rewrite the log's records holding forgotten words to keep only their id, time and that
    something was forgotten."""
    path = paths.lessons_log_file()
    raw = read_raw(path)
    if raw is None:
        raise RuntimeError("The lessons' log can't be read, so the words are still in it")
    out: list[str] = []
    for record in records(raw):
        fields = _fields(record)
        if any(isinstance(fields.get(k), str) and holds(str(fields[k])) for k in _WORDED):
            record = json.dumps({"id": fields.get("id"), "at": fields.get("at"), "op": "forget"})
        out.append(record)
    if out != records(raw):
        write_file(path, "".join(f"{record}\n" for record in out))


def _id() -> str:
    return "lch_" + secrets.token_hex(6)
