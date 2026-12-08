"""The memory log: every change written to USER.md and MEMORY.md, and the user's Keep and Dismiss
of what Atlas heard, oldest first. A torn or unreadable line is skipped; the log never decides what
memory holds, the files do.
"""

import json
import logging
import secrets
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass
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
    if not changes:
        return
    lines = "".join(
        _record(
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
        )
        + "\n"
        for op, text, was in changes
    )
    try:
        append_records(paths.memory_log_file(), lines)
    except OSError as error:
        logger.warning("Memory log not written: %s", error)


def read() -> list[MemoryChange] | None:
    """Every change recorded, oldest first; None when the log exists but can't be read."""
    path = paths.memory_log_file()
    if not path.exists():
        return []
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return [change for line in records(raw) if (change := _parsed(line))]


def forget() -> None:
    """Delete the log (the user's Forget everything)."""
    with suppress(FileNotFoundError):
        paths.memory_log_file().unlink()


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
    return [
        change
        for at, change in enumerate(changes)
        if change.op == "remove"
        and change.source == "forgotten"
        and not any(
            later.op in ("add", "replace")
            and (later.target, later.text) == (change.target, change.text)
            for later in changes[at + 1 :]
        )
    ]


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
