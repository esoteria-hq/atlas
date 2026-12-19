"""Archived memory: the lines moved out of USER.md and MEMORY.md to keep each within its limit,
still true and still findable (docs/adr/2026-10-31-a-full-memory-file-makes-room.md).
"""

import hashlib
import json
import logging
import os
import threading
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any, cast

from atlas import paths
from atlas.memory import layout, log
from atlas.memory.evidence import parse as parse_evidence
from atlas.memory.files import records, write_file
from atlas.memory.layout import CHAR_LIMIT, RULES, Line, Section, Target, render, used
from atlas.memory.matching import find_unique_match, sharing_words

logger = logging.getLogger(__name__)

_FILE_NAMES: dict[Target, str] = {"user": "USER.md", "memory": "MEMORY.md"}
# The most archived lines the memory upkeep is shown at once.
SHOWN_TO_UPKEEP = 10


@dataclass(frozen=True)
class Archived:
    """A line moved out of its file: the line as its file held it, where it stood among its
    section's lines (Undo puts it back there), when it moved (Unix seconds), and the pending
    active-file hash that retires it once committed (None otherwise)."""

    line: Line
    at: int
    moved_at: float
    after_write: str | None = None

    @property
    def target(self) -> Target:
        return self.line.target


def making_room(
    target: Target, before: list[Line], after: list[Line], *, now: float
) -> tuple[list[Line], list[Archived]]:
    """`after` with the lines that leave to bring it within its limit, and those lines, when a
    save grows the file `before` was past the limit; `after` as it is otherwise (a change that
    frees room in a file already over it moves nothing). May still be over the limit when nothing
    else can leave: a section that `stays` never does."""
    total = used(target, after)
    if total <= CHAR_LIMIT or total <= used(target, before):
        return after, []
    held = {line.text for line in before}
    order = sorted(
        (i for i, line in enumerate(after) if not RULES[line.section].stays),
        key=lambda i: _leaves_first(after[i], i, written=after[i].text not in held),
    )
    gone: set[int] = set()
    kept = after
    for index in order:
        if used(target, kept) <= CHAR_LIMIT:
            break
        gone.add(index)
        kept = [line for i, line in enumerate(after) if i not in gone]
    moved = [
        Archived(line, _place_in_section(after, i), now)
        for i, line in enumerate(after)
        if i in gone
    ]
    return kept, moved


def held() -> list[Archived]:
    """Every archived line, in the order they moved; none when the file can't be read (logged)."""
    found = _read()
    if found is None:
        logger.warning("Archived memory can't be read right now")
        return []
    return found


def read() -> list[Archived] | None:
    """Every archived line in file order; None when unreadable, never an assumed empty archive."""
    return _read()


def keep(moved: Sequence[Archived]) -> None:
    """Add `moved` to Archived memory, each in place of an archived line of its file with the same
    words. Only the memory writer calls it, under its lock. Raises RuntimeError when the file
    can't be read or written: nothing moves out of a file it couldn't reach."""
    if not moved:
        return
    found = _read()
    if found is None:
        raise RuntimeError("Archived memory can't be read, so no line moved to it")
    taken = {(each.target, each.line.text) for each in moved}
    _write([each for each in found if (each.target, each.line.text) not in taken] + list(moved))


def take_out(target: Target, text: str) -> Archived | None:
    """Take the archived line of `target` that reads `text` out of Archived memory (it is back in
    its file); None when there is none, or Archived memory can't be read (logged: the line is
    then in both, never in neither). Only the memory writer calls it, under its lock."""
    found = _read()
    if found is None:
        logger.warning("Archived memory can't be read, so a line back in its file stays there too")
        return None
    line = next((each for each in found if (each.target, each.line.text) == (target, text)), None)
    if line is not None:
        _write([each for each in found if (each.target, each.line.text) != (target, text)])
    return line


def candidates(target: Target, active: list[Line], omitted: set[str] | None = None) -> list[Line]:
    """Active lines followed by archived ones of this file, each text once. A batch omits the
    words its earlier operations already superseded. The caller holds the writer's lock."""
    seen = {line.text for line in active} | (omitted or set())
    return active + [
        each.line for each in held() if each.target == target and each.line.text not in seen
    ]


def with_evidence(target: Target, before: list[Line], after: list[Line]) -> list[Line]:
    """Keep an archived fact's original evidence when saving its words or updating its field.
    An explicit section choice stays the caller's. Called under the writer's lock."""
    previous = [each.line for each in reversed(held()) if each.target == target]
    past = {line.text: line for line in previous}
    active = {line.text for line in before}
    enriched: list[Line] = []
    for line in after:
        was = past.get(line.text) or next(
            (each for each in previous if layout.same_field(each, line)), None
        )
        enriched.append(
            replace(line, evidence=was.evidence)
            if was is not None and line.text not in active and not line.evidence
            else line
        )
    return enriched


def prepare(
    target: Target, active: list[Line], changes: Sequence[tuple[log.Operation, str, str | None]]
) -> None:
    """Stage archive retirements before the active file is written. Only its exact final content
    commits them, so a crash before logging can finish and a failed active write loses no fact.
    New archived lines must already be durable. Called under the writer's lock."""
    retired: dict[str, bool] = {}
    for op, text, was in changes:
        if op == "replace" and was is not None:
            retired[was] = True
        if op in ("add", "replace", "remove"):
            retired[text] = op == "remove"
    found = _required()
    written = {text for text, superseded in retired.items() if not superseded}
    answers = [line for line in [*active, *(each.line for each in found)] if line.text in written]
    digest = _digest(target, active)
    marked = [
        replace(each, after_write=digest)
        if each.target == target
        and (
            retired.get(each.line.text, False)
            or any(
                each.line.text != answer.text and layout.same_field(each.line, answer)
                for answer in answers
            )
        )
        else each
        for each in found
    ]
    if marked != found:
        _write(marked)


def reconcile(target: Target, active: list[Line]) -> None:
    """Remove active duplicates and finish retirements whose active write committed, even before
    its log. Discard an uncommitted retirement after a failed active write, preserving the fact.
    Raises RuntimeError if the archive can't be read or written; called under the writer's lock.
    See docs/adr/2026-10-31-archive-retirements-follow-the-active-write.md."""
    found = _required()
    digest = _digest(target, active)
    texts = {line.text for line in active}
    kept = [
        replace(each, after_write=None) if each.target == target else each
        for each in found
        if each.target != target or (each.line.text not in texts and each.after_write != digest)
    ]
    if kept != found:
        _write(kept)


def _required() -> list[Archived]:
    found = _read()
    if found is None:
        raise RuntimeError("Archived memory can't be read, so this write couldn't finish")
    return found


def _digest(target: Target, active: list[Line]) -> str:
    return hashlib.sha256(render(target, active).encode()).hexdigest()


def named(target: Target, text: str) -> Archived | None:
    """The archived line of `target` that `text` names (its words, or a unique part of them, as a
    replace's old_text names a line), or None."""
    of_target = [each for each in held() if each.target == target]
    index, _ = find_unique_match([each.line.text for each in of_target], text.strip())
    return None if index is None else of_target[index]


def closest(text: str, limit: int = SHOWN_TO_UPKEEP) -> list[Archived]:
    """The archived lines sharing the most words with `text`, best first."""
    found = held()
    return [found[i] for i in sharing_words([each.line.text for each in found], text, limit)]


def shown(archived: Archived) -> dict[str, Any]:
    """An archived line as the memory upkeep is shown it: its words, the file
    and section it left, and when and where it was learned in words (None before Atlas kept
    that)."""
    evidence = parse_evidence(archived.line.evidence)
    return {
        "line": archived.line.text,
        "file": _FILE_NAMES[archived.target],
        "section": RULES[archived.line.section].title,
        "learned": None if evidence is None else evidence.words(),
    }


def forget_holding(forgotten: Callable[[str], bool]) -> None:
    """Take every archived line whose words are `forgotten` out of Archived memory: the user's
    Forget. Only the memory writer calls it, under its lock. Raises RuntimeError when the file
    can't be read."""
    found = _read()
    if found is None:
        raise RuntimeError("Archived memory can't be read, so nothing was forgotten from it")
    kept = [each for each in found if not forgotten(each.line.text)]
    if len(kept) != len(found):
        _write(kept)


def holding(forgotten: Callable[[str], bool]) -> bool:
    """Whether Archived memory still holds a line whose words are `forgotten` (or can't be read,
    so it can't be said not to)."""
    found = _read()
    return found is None or any(forgotten(each.line.text) for each in found)


def forget_by_teammate(teammate_id: str) -> set[str]:
    """Remove archived lines authored by `teammate_id`, returning their learning ids."""
    found = _read()
    if found is None:
        return set()
    gone_ids: set[str] = set()
    kept: list[Archived] = []
    for each in found:
        evidence = parse_evidence(each.line.evidence)
        if evidence is not None and evidence.author.id == teammate_id:
            gone_ids.add(evidence.learning)
            gone_ids.update(evidence.earlier)
        else:
            kept.append(each)
    if len(kept) != len(found):
        _write(kept)
    return gone_ids


type _StatKey = tuple[int, int, int, int, int]

_CACHE_LOCK = threading.RLock()
_cache: tuple[str, _StatKey, tuple[Archived, ...]] | None = None


def _stat_of(path: Path) -> _StatKey:
    st = path.stat()
    return (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)


def _invalidate_cache() -> None:
    global _cache
    with _CACHE_LOCK:
        _cache = None


def forget_all() -> None:
    """Delete Archived memory (the user's Forget everything). Called under the writer's lock."""
    with suppress(FileNotFoundError):
        paths.archived_memory_file().unlink()
    _invalidate_cache()


def _leaves_first(line: Line, index: int, *, written: bool) -> tuple[int, int, date, int, int]:
    evidence = parse_evidence(line.evidence)
    if evidence is None:
        return (1, int(written), date.min, -1, index)
    message = int(evidence.message) if evidence.message and evidence.message.isdigit() else -1
    return (0 if evidence.inferred else 1, int(written), evidence.on, message, index)


def _place_in_section(lines: list[Line], index: int) -> int:
    section = lines[index].section
    return sum(1 for line in lines[:index] if line.section == section)


def _read() -> list[Archived] | None:
    global _cache
    path = paths.archived_memory_file()
    path_str = str(path)
    try:
        stat_key = _stat_of(path)
    except FileNotFoundError:
        _invalidate_cache()
        return []
    except OSError:
        _invalidate_cache()
        return None
    with _CACHE_LOCK:
        if _cache is not None and _cache[0] == path_str and _cache[1] == stat_key:
            return list(_cache[2])
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            st = os.fstat(fh.fileno())
            raw = fh.read()
    except FileNotFoundError:
        _invalidate_cache()
        return []
    except (OSError, UnicodeDecodeError):
        _invalidate_cache()
        return None
    actual_stat: _StatKey = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)
    parsed = tuple(each for line in records(raw) if (each := _parsed(line)) is not None)
    with _CACHE_LOCK:
        _cache = (path_str, actual_stat, parsed)
    return list(parsed)


def _write(lines: list[Archived]) -> None:
    global _cache
    path = paths.archived_memory_file()
    _invalidate_cache()
    write_file(
        path,
        "".join(json.dumps(_fields(each), ensure_ascii=False) + "\n" for each in lines),
    )
    if all(each.line.text.strip() for each in lines):
        try:
            stat_key = _stat_of(path)
        except OSError:
            return
        with _CACHE_LOCK:
            _cache = (str(path), stat_key, tuple(lines))


def _fields(archived: Archived) -> dict[str, Any]:
    line = archived.line
    return {
        "target": line.target,
        "section": line.section,
        "text": line.text,
        "evidence": line.evidence,
        "at": archived.at,
        "moved_at": archived.moved_at,
        **({"after_write": archived.after_write} if archived.after_write is not None else {}),
    }


def _parsed(raw: str) -> Archived | None:
    try:
        fields = cast(dict[str, Any], json.loads(raw))
        rule = RULES.get(cast(Section, fields["section"]))
        valid = (
            rule is not None
            and rule.target == fields["target"]
            and isinstance(fields["text"], str)
            and fields["text"].strip()
            and isinstance(fields["evidence"], str)
            and isinstance(fields["at"], int)
            and isinstance(fields["moved_at"], int | float)
        )
        if not valid or rule is None:
            return None
        return Archived(
            Line(rule.key, fields["text"], fields["evidence"]),
            fields["at"],
            fields["moved_at"],
            fields.get("after_write") if isinstance(fields.get("after_write"), str) else None,
        )
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
