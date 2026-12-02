"""Forget in memory: a line's words, every wording it had, and every line on one of their topics,
taken out of USER.md, MEMORY.md and the copies kept of them (`<file>.bak.<time>`), Archived
memory, the daily files (Heard, not yet kept among them, and where each learning came from) and
the memory log, whose records about them keep only that something was forgotten, and LESSONS.md
with its change log and copies (`atlas.memory.lessons`); and Forget everything's emptying of all
of them (`forget_all`) (.scratch/atlas-memory/spec.md, Remove and
Forget; docs/adr/2026-10-31-forget-purges-everywhere-and-keeps-a-marker.md).

All of it runs under the lock every memory writer takes, so no save lands halfway through. The
caller keeps the "don't relearn" marker first, so a writer that checks markers after that refuses
the topic, and one that wrote before is purged here. The memory log, which names the line's other
wordings, is rewritten last, and a Forget run again also takes every topic its marker kept
(`Forgetting.with_topics`), so one that stopped halfway is finished by the next. `still_holding`
reads every store again: Atlas says "forgotten" only once it names none.
"""

import os
import re
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path
from typing import Literal

from atlas.forgotten_topics import Topic, topic_of
from atlas.memory import archive, daily, layout, lessons, log
from atlas.memory.evidence import parse as parse_evidence
from atlas.memory.files import file_lock, path_of, read_raw, snapshot_lock, write_file
from atlas.memory.layout import SECTIONS, SELLING_LABELS, Line, Target, value_of
from atlas.memory.old_files import convert_unlocked, lines_of

# A memory store Forget takes the words out of.
type Store = Literal[
    "USER.md", "MEMORY.md", "Archived memory", "daily files", "memory log", "LESSONS.md"
]
_FILE_NAMES: dict[Target, Store] = {"user": "USER.md", "memory": "MEMORY.md"}
_TARGETS: tuple[Target, ...] = ("memory", "user")
# The labels a line's own field gives it ("Name: Dana", "The ask: a call"), which say nothing of
# its topic; any other colon ("at 9:30", "https://") is the line's own words.
_FIELD_LABELS = frozenset(
    label.casefold()
    for label in (*SELLING_LABELS.values(), *(rule.title for rule in SECTIONS if rule.single))
)
# A line of a memory file as written: its bullet, a card field's label and its evidence aside.
_WRITTEN = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\*\*(?P<label>[^*]+?):\*\*\s*)?(?P<words>.*?)\s*(?:<!--.*-->\s*)?$"
)


@dataclass(frozen=True)
class Forgetting:
    """What is forgotten: every wording of the line (`of_line`), the one the user forgot first, as
    the page showed it, each wording's topic, and the topics its marker already kept (`kept`,
    their labels: the wordings an earlier Forget of the line found)."""

    wordings: tuple[str, ...]
    kept: tuple[str, ...] = ()

    @property
    def words(self) -> str:
        return self.wordings[0]

    @cached_property
    def topics(self) -> tuple[Topic, ...]:
        """Each wording's topic, once, the forgotten wording's first, then those its marker
        already kept: what its marker keeps."""
        found = [topic_of(_without_its_label(wording)).label for wording in self.wordings]
        return tuple(Topic(label) for label in dict.fromkeys((*found, *self.kept)))

    def with_topics(self, kept: Sequence[str]) -> "Forgetting":
        """This Forget, also taking the topics the line's marker keeps (their labels)."""
        return replace(self, kept=tuple(kept))

    def holds(self, text: str) -> bool:
        """Whether `text` is one of the line's wordings or on one of their topics."""
        return bool(text.strip()) and (
            self.worded(text) or any(topic.holds(text) for topic in self.topics)
        )

    def mentioned_in(self, text: str) -> bool:
        """Whether a whole text (a Glance's window) is one of the line's wordings, or mentions one
        of their topics anywhere (`Topic.mentioned_in`)."""
        return bool(text.strip()) and (
            self.worded(text) or any(topic.mentioned_in(text) for topic in self.topics)
        )

    def worded(self, text: str) -> bool:
        """Whether `text` is one of the line's wordings, case and end stop aside."""
        return any(_same(text, wording) for wording in self.wordings)


def of_line(words: str) -> Forgetting:
    """What the user's Forget of the line `words` takes: every wording the memory log says the
    line had, before and after `words` (what each edit, Undo or move overwrote, and what it
    became), followed both ways until none is left, so forgetting "Lives in Pune." or "Lives in
    Mumbai." after an edit from one to the other takes both. Running it on any of them finds the
    same wordings. Only the line's own wordings are followed: another line that once read like
    one of them keeps what it became. An unreadable log adds none; `still_holding` then names
    it."""
    forgetting = Forgetting((words,))
    links = [(change.was, change.text) for change in log.read() or [] if change.was and change.text]
    while True:
        found = [
            other
            for was, became in links
            for seen, other in ((became, was), (was, became))
            if forgetting.worded(seen) and not forgetting.worded(other)
        ]
        if not found:
            return forgetting
        forgetting = Forgetting((*forgetting.wordings, *dict.fromkeys(found)))


def purge(forgetting: Forgetting) -> None:
    """Take the words out of every memory store, under the writers' lock, the memory log last. A
    memory file that can't be read, or holds text outside its sections, is left as it is
    (`still_holding` names it). Archive retirements are resolved before changing active memory; an
    unreadable archive leaves active memory alone too, preserving the proof needed to finish
    those retirements. Raises RuntimeError or OSError when a store can't be rewritten, having
    left the stores after it, the log among them, for the next Forget."""
    with file_lock(snapshot_lock()):
        convert_unlocked()
        with file_lock(path_of("user")), file_lock(path_of("memory")):
            learnings: set[str] = set()
            for target in _TARGETS:
                learnings |= _purge_file(target, forgetting)
                _purge_copies(target, forgetting)
            with suppress(RuntimeError):
                archive.forget_holding(forgetting.holds)
            daily.forget_holding(forgetting.holds, learnings)
            log.forget_holding(forgetting.holds)
        lessons.forget_holding(forgetting.holds)


def still_holding(forgetting: Forgetting) -> list[Store]:
    """The memory stores that still hold the words, or can't be read to say they don't."""
    held: list[Store] = []
    with file_lock(snapshot_lock()):
        for target in ("user", "memory"):
            raw = read_raw(path_of(target))
            if _file_holds(target, raw, forgetting) or _copies_hold(target, forgetting):
                held.append(_FILE_NAMES[target])
        if archive.holding(forgetting.holds):
            held.append("Archived memory")
        if daily.holding(forgetting.holds):
            held.append("daily files")
        if log.holding(forgetting.holds):
            held.append("memory log")
        if lessons.holding(forgetting.holds):
            held.append("LESSONS.md")
    return held


def _purge_file(target: Target, forgetting: Forgetting) -> set[str]:
    """Take the forgotten lines out of `target`'s file, each logged as a forget; the learnings
    their evidence names."""
    path = path_of(target)
    raw = read_raw(path)
    if raw is None or _outside(target, raw):
        return set()
    lines = lines_of(target, raw)
    try:
        archive.reconcile(target, lines)
    except RuntimeError:
        return set()
    gone = [line for line in lines if forgetting.holds(line.text)]
    if not gone:
        return set()
    write_file(path, layout.render(target, [line for line in lines if line not in gone]))
    log.append(target, [("forget", "", None) for _ in gone], session_id=None)
    return {learning for line in gone for learning in _learnings_of(line)}


def _file_holds(target: Target, raw: str | None, forgetting: Forgetting) -> bool:
    """Whether a file's lines, or any text outside them, still hold the words (never its own
    guidance or where a line came from); a file that can't be read can't be said not to."""
    if raw is None:
        return True
    if layout.is_layout(raw):
        parsed = layout.parse(target, raw)
        texts = [*(line.text for line in parsed.lines), *parsed.unplaced]
    else:
        texts = [*(line.text for line in lines_of(target, raw)), *raw.splitlines()]
    return any(forgetting.holds(text) for text in texts)


def _copies(target: Target) -> list[Path]:
    """The copies kept of `target`'s file: its text before it was converted, or when a write found
    text outside its sections (`<file>.bak.<time>`)."""
    path = path_of(target)
    return sorted(path.parent.glob(f"{path.name}.bak.*"))


def _purge_copies(target: Target, forgetting: Forgetting) -> None:
    """Rewrite each copy of `target`'s file without the lines that hold the words, every other
    byte as it was. A copy that can't be read or rewritten is left (`still_holding` names its
    file)."""
    for copy in _copies(target):
        with suppress(OSError):
            lines = copy.read_bytes().split(b"\n")
            kept = [line for line in lines if not _written_holds(line, forgetting)]
            if len(kept) != len(lines):
                temporary = copy.with_name(f".{copy.name}.rewriting")
                try:
                    temporary.write_bytes(b"\n".join(kept))
                    os.replace(temporary, copy)
                finally:
                    temporary.unlink(missing_ok=True)


def _copies_hold(target: Target, forgetting: Forgetting) -> bool:
    """Whether a copy of `target`'s file still holds the words, or can't be read to say."""
    for copy in _copies(target):
        try:
            lines = copy.read_bytes().split(b"\n")
        except OSError:
            return True
        if any(_written_holds(line, forgetting) for line in lines):
            return True
    return False


def _written_holds(written: bytes, forgetting: Forgetting) -> bool:
    """Whether a line of a memory file's copy, in either shape, holds the words."""
    found = _WRITTEN.match(written.decode("utf-8", errors="replace"))
    if found is None:
        return False
    words, label = found["words"], found["label"]
    return forgetting.holds(words) or bool(label and forgetting.holds(f"{label}: {words}"))


def _without_its_label(wording: str) -> str:
    """A line's words after its own field's label ("Dana" of "Name: Dana"), else all of them."""
    label = wording.partition(":")[0].strip().casefold()
    return value_of(wording) if label in _FIELD_LABELS else wording


def _outside(target: Target, raw: str) -> bool:
    if not layout.is_layout(raw):
        return bool(raw.strip())
    return bool(layout.parse(target, raw).unplaced)


def _learnings_of(line: Line) -> list[str]:
    evidence = parse_evidence(line.evidence)
    return [] if evidence is None else [evidence.learning, *evidence.earlier]


def _same(a: str, b: str) -> bool:
    """Two lines that say the same, whatever their case and end stop."""
    return a.casefold().strip().rstrip(". ") == b.casefold().strip().rstrip(". ")


def forget_all() -> bool:
    """Empty USER.md and MEMORY.md to their layout, each under the lock every writer takes, and
    delete their drift copies (`<file>.bak.<time>`), the memory log, Archived memory and the daily
    files, and LESSONS.md with its log and copies (`lessons.forget_all`): the user's Forget
    everything. True when either file, Archived memory or LESSONS.md held a line. Raises
    RuntimeError, having emptied neither memory file, when one exists but can't be read."""
    files = [path_of(target) for target in _TARGETS]
    with file_lock(snapshot_lock()), file_lock(files[0]), file_lock(files[1]):
        raws = [read_raw(path) for path in files]
        if any(raw is None for raw in raws):
            raise RuntimeError("A memory file can't be read, so neither was emptied.")
        held = any(lines_of(t, raw or "") for t, raw in zip(_TARGETS, raws, strict=True))
        held = held or bool(archive.held())
        for target, path in zip(_TARGETS, files, strict=True):
            write_file(path, layout.render(target, []))
            for copy in path.parent.glob(f"{path.name}.bak.*"):
                copy.unlink(missing_ok=True)
        log.forget()
        archive.forget_all()
        daily.forget_all()
        held = lessons.forget_all() or held
    return held
