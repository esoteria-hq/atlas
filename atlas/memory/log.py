"""The memory log: every change written to USER.md and MEMORY.md, and the user's Keep and Dismiss
of what Atlas heard, oldest first. A torn or unreadable line is skipped; the log never decides what
memory holds, the files do.
"""

import json
import logging
import os
import secrets
import threading
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from atlas import paths
from atlas.config_proactivity import LEVEL_NOTIFICATIONS, Bringing
from atlas.memory.files import append_records, records

logger = logging.getLogger(__name__)

# move: carried into sections; archive: moved to Archived memory; forget: what is left, no words.
type Operation = Literal["add", "replace", "remove", "move", "archive", "dismiss", "forget"]
OPERATIONS: tuple[Operation, ...] = (
    "add",
    "replace",
    "remove",
    "move",
    "archive",
    "dismiss",
    "forget",
)
# The user's own change on What Atlas knows; `forgotten` is Remove's stored name. None: Atlas's own.
type Source = Literal["told", "corrected", "forgotten", "undone", "kept", "dismissed"]
SOURCES: tuple[Source, ...] = ("told", "corrected", "forgotten", "undone", "kept", "dismissed")


@dataclass(frozen=True)
class MemoryChange:
    """One entry added, replaced, removed or moved to Archived memory, or a heard one dismissed.
    `text` is the entry after the change (the one taken out, for a remove or an archive); `was` is
    what a replace overwrote; `source` is None when Atlas made it."""

    id: str
    at: float
    target: Literal["memory", "user"]
    op: Operation
    text: str
    was: str | None
    session_id: str | None
    source: Source | None = None
    moved_from: Literal["memory", "user"] | None = None
    learning: str | None = None
    level: Bringing | None = None


type _StatKey = tuple[int, int, int, int, int]


@dataclass(frozen=True)
class _LogCache:
    path: str
    stat: _StatKey
    changes: tuple[MemoryChange, ...]
    standing: tuple[MemoryChange, ...]


_CACHE_LOCK = threading.RLock()
_cache: _LogCache | None = None


def _stat_of(path: Path) -> _StatKey:
    st = path.stat()
    return (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)


def _invalidate_cache() -> None:
    global _cache
    with _CACHE_LOCK:
        _cache = None


def _update_standing(
    standing: tuple[MemoryChange, ...], added: Sequence[MemoryChange]
) -> tuple[MemoryChange, ...]:
    current = list(standing)
    for change in added:
        if change.op in ("add", "replace"):
            key = (change.target, change.text)
            current = [each for each in current if (each.target, each.text) != key]
        elif change.op == "remove" and change.source == "forgotten":
            current.append(change)
    return tuple(current)


def append(
    target: Literal["memory", "user"],
    changes: Sequence[tuple[Operation, str, str | None]],
    *,
    at: float,
    session_id: str | None,
    source: Source | None = None,
    moved_from: Literal["memory", "user"] | None = None,
    learnings: Mapping[str, str] | None = None,
    level: Bringing | None = None,
) -> None:
    """Record `(op, text, was)` changes made `at` to `target` (moves from `moved_from`), an add or
    replace naming the learning `learnings` gives its words, a remove the `level` its line moved
    to. Called under the store's lock; a failure to record is logged, never raised, since the
    change itself is already on disk."""
    global _cache
    if not changes:
        return
    built = [
        MemoryChange(
            secrets.token_hex(6),
            at,
            target,
            op,
            text,
            was,
            session_id,
            source,
            moved_from if op == "move" else None,
            (learnings or {}).get(text) if op in ("add", "replace", "dismiss") else None,
            level if op == "remove" else None,
        )
        for op, text, was in changes
    ]
    lines = "".join(_record(each) + "\n" for each in built)
    path = paths.memory_log_file()
    path_str = str(path)
    prev_cache: tuple[tuple[MemoryChange, ...], tuple[MemoryChange, ...]] | None = None
    try:
        st_before: _StatKey | None = _stat_of(path)
    except FileNotFoundError:
        st_before = None
        prev_cache = ((), ())
    except OSError:
        st_before = None
    if st_before is not None:
        with _CACHE_LOCK:
            if _cache is not None and _cache.path == path_str and _cache.stat == st_before:
                prev_cache = (_cache.changes, _cache.standing)
    try:
        append_records(path, lines)
    except OSError as error:
        logger.warning("Memory log not written: %s", error)
        _invalidate_cache()
        return
    if prev_cache is not None:
        try:
            st_after = _stat_of(path)
        except OSError:
            _invalidate_cache()
        else:
            all_changes = prev_cache[0] + tuple(built)
            all_standing = _update_standing(prev_cache[1], built)
            with _CACHE_LOCK:
                _cache = _LogCache(path_str, st_after, all_changes, all_standing)
    else:
        _invalidate_cache()


def _load_cached() -> _LogCache | None:
    global _cache
    path = paths.memory_log_file()
    path_str = str(path)
    try:
        stat_key = _stat_of(path)
    except FileNotFoundError:
        _invalidate_cache()
        return _LogCache(path_str, (-1, -1, -1, -1, -1), (), ())
    except OSError:
        _invalidate_cache()
        return None
    with _CACHE_LOCK:
        if _cache is not None and _cache.path == path_str and _cache.stat == stat_key:
            return _cache
    try:
        with path.open("r", encoding="utf-8") as fh:
            st = os.fstat(fh.fileno())
            raw = fh.read()
    except FileNotFoundError:
        _invalidate_cache()
        return _LogCache(path_str, (-1, -1, -1, -1, -1), (), ())
    except (OSError, UnicodeDecodeError):
        _invalidate_cache()
        return None
    actual_stat: _StatKey = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino, st.st_mode)
    parsed = tuple(change for line in records(raw) if (change := _parsed(line)))
    entry = _LogCache(path_str, actual_stat, parsed, tuple(removes_standing(parsed)))
    with _CACHE_LOCK:
        _cache = entry
    return entry


def read() -> list[MemoryChange] | None:
    """Every change recorded, oldest first; None when the log exists but can't be read."""
    loaded = _load_cached()
    return None if loaded is None else list(loaded.changes)


def standing_removes() -> list[MemoryChange]:
    """Cached `removes_standing(read() or [])` for callers checking user removals repeatedly."""
    loaded = _load_cached()
    return [] if loaded is None else list(loaded.standing)


def forget() -> None:
    """Delete the log (the user's Forget everything)."""
    with suppress(FileNotFoundError):
        paths.memory_log_file().unlink()
    _invalidate_cache()


def forget_holding(forgotten: Callable[[str], bool]) -> None:
    """Make each record whose words (as written or as overwritten) are `forgotten` a forget
    record, keeping its id, time and file only: the user's Forget. Called under the store's
    lock. Raises OSError when the log can't be rewritten."""
    path = paths.memory_log_file()
    if not path.exists():
        return
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        logger.warning("Memory log %s not read during forget: %s", path.name, error)
        return
    lines = records(raw)
    rewritten = [left for line in lines if (left := _forgotten(line, forgotten)) is not None]
    if rewritten != lines:
        temporary = path.with_name(f".{path.name}.{secrets.token_hex(4)}")
        try:
            temporary.write_text(
                "".join(line + "\n" for line in rewritten), encoding="utf-8", newline="\n"
            )
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        _invalidate_cache()


def holding(forgotten: Callable[[str], bool]) -> bool:
    """Whether a record's words are still `forgotten` ones (or the log can't be read)."""
    changes = read()
    return changes is None or any(
        forgotten(change.text) or forgotten(change.was or "") for change in changes
    )


def wrote(change: MemoryChange) -> bool:
    """A change that wrote its line: never a remove or a move, nor an Undo putting one back."""
    return change.op in ("add", "replace") and change.source != "undone"


def removes_standing(changes: Sequence[MemoryChange]) -> list[MemoryChange]:
    """The user's Removes (a remove stored `forgotten`) whose line nothing wrote again after:
    neither Undo nor a later save of the same words."""
    written_after: set[tuple[Literal["memory", "user"], str]] = set()
    standing: list[MemoryChange] = []
    for change in reversed(changes):
        key = (change.target, change.text)
        if change.op in ("add", "replace"):
            written_after.add(key)
        elif change.op == "remove" and change.source == "forgotten" and key not in written_after:
            standing.append(change)
    standing.reverse()
    return standing


def writer_of(
    changes: Sequence[MemoryChange], target: Literal["memory", "user"], text: str
) -> MemoryChange | None:
    """The newest change that wrote the line `text` of `target`, followed back through the moves
    that carried it into the layout; None when the log never saw it written."""
    for change in reversed(changes):
        if change.target != target or change.text != text:
            continue
        if wrote(change):
            return change
        if change.op == "move" and change.moved_from and change.was is not None:
            earlier = changes[: changes.index(change)]
            return writer_of(earlier, change.moved_from, change.was)
    return None


def reads_now(
    changes: Sequence[MemoryChange], change: MemoryChange
) -> tuple[Literal["memory", "user"], str]:
    """Where `change`'s line is now and its words, followed forward through later moves."""
    target, text = change.target, change.text
    for later in changes[changes.index(change) + 1 :]:
        if later.op == "move" and later.moved_from == target and later.was == text:
            target, text = later.target, later.text
    return target, text


def _forgotten(line: str, forgotten: Callable[[str], bool]) -> str | None:
    change = _parsed(line)
    if change is None:
        return None if forgotten(line) else line
    if not (forgotten(change.text) or forgotten(change.was or "")):
        return line
    left = MemoryChange(change.id, change.at, change.target, "forget", "", None, None)
    return _record(left)


def _record(change: MemoryChange) -> str:
    fields = asdict(change)
    if change.level is None:
        del fields["level"]
    return json.dumps(fields, ensure_ascii=False)


def _parsed(line: str) -> MemoryChange | None:
    try:
        fields: Any = json.loads(line)
        valid = (
            fields.get("target") in ("memory", "user")
            and fields.get("op") in OPERATIONS
            and isinstance(fields.get("text"), str)
            and isinstance(fields.get("at"), int | float)
            and fields.get("source") in (None, *SOURCES)
            and fields.get("moved_from") in (None, "memory", "user")
            and isinstance(fields.get("learning"), str | None)
            and fields.get("level") in (None, *LEVEL_NOTIFICATIONS)
        )
        return MemoryChange(**fields) if valid else None
    except (AttributeError, ValueError, TypeError):
        return None
