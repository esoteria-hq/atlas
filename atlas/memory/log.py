"""The memory log: every change written to USER.md and MEMORY.md, and the user's Keep and Dismiss
of what Atlas heard, oldest first, so What Atlas knows can say where each line came from and what
Atlas learned lately. It keeps every change however long it grows: only the user's Forget changes
a record, to one that says only that something was forgotten, and Forget everything deletes it.

The store appends while it still holds the lock it wrote under, so the log's order is the files'.
A torn or unreadable line is skipped; the log never decides what memory holds, the files do.
"""

import json
import logging
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import asdict, dataclass
from typing import Any, Literal

from atlas import paths
from atlas.config_proactivity import LEVEL_NOTIFICATIONS, Bringing
from atlas.memory.files import append_records, records

logger = logging.getLogger(__name__)

# A move is a line carried into sections (`atlas.memory.convert`): it wrote nothing new, so
# where the line came from is the change that first wrote it as `was` in `moved_from`. An archive
# is a line moved out of its file to Archived memory to make room (`atlas.memory.archive`). A
# dismiss is the user taking a heard learning off Heard, not yet kept: it changes no file. A forget
# is all that is left of a change whose words the user forgot, or of a line Forget took out: its
# time and file, no words.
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
# The rep's own change on What Atlas knows: told (added a line or answered How you sell),
# corrected (edited a line), forgotten (the stored name of Remove: took one out, undoable), undone
# (Undo put back what a change took off, so readers take the line as the record that first wrote
# it), kept (added a line Atlas heard from someone else), dismissed (took one off Heard, not yet
# kept). None: Atlas's own.
type Source = Literal["told", "corrected", "forgotten", "undone", "kept", "dismissed"]
SOURCES: tuple[Source, ...] = ("told", "corrected", "forgotten", "undone", "kept", "dismissed")


@dataclass(frozen=True)
class MemoryChange:
    """One entry added, replaced, removed or moved to Archived memory, or a heard one dismissed.
    `text` is the entry as it reads after the change (for a remove or an archive, the entry taken
    out; for a dismiss, the learning's words); `was` is what a replace overwrote. `session_id` is
    the session whose run wrote it, None when no session did; `source` is the user's own change,
    None when Atlas made it. `learning` is the id of the daily file's learning an add or replace
    wrote (or a dismiss took off Heard), None when nothing was said to learn it from (or before
    daily files). `level` is, for Atlas's remove of a Preference that said only how much it brings
    (`store.how_much_moved`), the level that says it now; None for every other change."""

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
    session_id: str | None,
    source: Source | None = None,
    moved_from: Literal["memory", "user"] | None = None,
    learnings: Mapping[str, str] | None = None,
    level: Bringing | None = None,
) -> None:
    """Record `(op, text, was)` changes made now to `target` (moves from `moved_from`), an add or
    replace naming the learning `learnings` gives its words, a remove the `level` its line moved
    to. Called under the store's lock; a failure to record is logged, never raised, since the
    change itself is already on disk."""
    if not changes:
        return
    at = time.time()  # noqa: TID251 - written before the clock rule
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
    """Delete the log (the rep's Forget everything)."""
    with suppress(FileNotFoundError):
        paths.memory_log_file().unlink()


def forget_holding(forgotten: Callable[[str], bool]) -> None:
    """Make each record whose words (as written or as overwritten) are `forgotten` a forget
    record, keeping its id, time and file only: the user's Forget. Called under the store's
    lock. Raises OSError when the log can't be rewritten."""
    path = paths.memory_log_file()
    if not path.exists():
        return
    lines = records(path.read_text(encoding="utf-8"))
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
    """The record `line`, or what is left of it once its words are forgotten; None for a torn
    line holding them, which says nothing else."""
    change = _parsed(line)
    if change is None:
        return None if forgotten(line) else line
    if not (forgotten(change.text) or forgotten(change.was or "")):
        return line
    left = MemoryChange(change.id, change.at, change.target, "forget", "", None, None)
    return _record(left)


def _record(change: MemoryChange) -> str:
    """`change` as one line of the log. A `level` only where one is named: the release before
    reads a record by its fields alone and drops one with a field it doesn't know."""
    fields = asdict(change)
    if change.level is None:
        del fields["level"]
    return json.dumps(fields, ensure_ascii=False)


def _parsed(line: str) -> MemoryChange | None:
    """A record as written, or None for a torn line or one some other hand changed."""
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
