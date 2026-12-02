"""What changed in a Drive document since Atlas last read it: the words taken out and put in, each
with a few words around it, against the text the newest kept observation of the file holds
(`observations.last_kept`), and who changed it last. The Decision model reads these in place of the
whole document, so a typo fixed reads as one word changed and a new ask as the words added; a
document Atlas keeps no complete text of reads whole, as the first time it saw it (ESO-242,
docs/adr/2026-11-01-jev-decides-which-ambient-events-wake-atlas.md)."""

import difflib
import json
import sqlite3
from typing import TypedDict, cast
from zoneinfo import ZoneInfo

from atlas.api import drive_comments
from atlas.harness.rep_time import on_rep_clock_at
from atlas.store import observations

# The words shown on each side of an edit.
_AROUND = 6
# The most edits kept, and the most characters of what one took out or put in.
_MOST_EDITS = 8
_MOST_CHARS = 300


class Edit(TypedDict):
    """One run of words taken out (`removed`) and put in (`added`), either of them empty, between
    the words before and after it as the document read before."""

    before: str
    removed: str
    added: str
    after: str


class SinceLastRead(TypedDict):
    """The change kept on a Drive observation as `since_last_read`: when Atlas last read the
    document, the edits since (none when only its name or other details changed) and how many
    more there were past the ones kept."""

    read_at: float
    edits: list[Edit]
    more_edits: int


def since_last_read(
    database: sqlite3.Connection, connection_id: str, file_id: str, current: dict[str, object]
) -> SinceLastRead | None:
    """What changed in the document's text between the newest kept observation of it and
    `current` (`google_current.snapshot`); None when Atlas keeps no complete text of an earlier
    read, or this read's text is incomplete."""
    then = observations.last_kept(database, "google.drive", connection_id, file_id)
    old, new = (_text(then.context) if then else None), _text(current)
    if then is None or old is None or new is None:
        return None
    edits = _edits(old, new)
    return SinceLastRead(
        read_at=then.occurred_at,
        edits=edits[:_MOST_EDITS],
        more_edits=max(0, len(edits) - _MOST_EDITS),
    )


def described(context: dict[str, object], zone: ZoneInfo | None) -> str | None:
    """The change as the Decision model reads it: the document, who owns it and who changed it
    last, then each comment and reply new since Atlas last read it (`drive_comments`) and each
    edit; None for a document Atlas hadn't read."""
    found = context.get("since_last_read")
    if not isinstance(found, dict):
        return None
    since = cast(SinceLastRead, found)
    resource = context.get("current_resource")
    file = cast(dict[str, object], resource).get("file") if isinstance(resource, dict) else None
    details = cast(dict[str, object], file) if isinstance(file, dict) else {}
    about = [
        f"owned by {details['owner']}" if details.get("owner") else "",
        f"last changed by {details['modified_by']}" if details.get("modified_by") else "",
    ]
    name = json.dumps(details.get("name", ""), ensure_ascii=False)
    lines = [
        f"What changed in the document {name}"
        + "".join(f", {part}" for part in about if part)
        + f", since Atlas last read it on {on_rep_clock_at(since['read_at'], zone)}:",
        *drive_comments.lines(context),
    ]
    lines += [f"{at}. {_said(edit)}" for at, edit in enumerate(since["edits"], 1)]
    if not since["edits"]:
        lines.append("Its text is the same as it was then.")
    elif since["more_edits"]:
        lines.append(f"And {since['more_edits']} more edits, not shown.")
    else:
        lines.append("Nothing else in its text changed.")
    return "\n".join(lines)


def _said(edit: Edit) -> str:
    def quoted(words: str) -> str:
        return json.dumps(words, ensure_ascii=False)

    if edit["removed"] and edit["added"]:
        return (
            f"Where it read {quoted('…' + _around(edit, edit['removed']) + '…')}, "
            f"it now reads {quoted('…' + _around(edit, edit['added']) + '…')}."
        )
    if edit["added"]:
        return f"Added after {quoted('…' + edit['before'])}: {quoted(edit['added'])}."
    return f"Taken out after {quoted('…' + edit['before'])}: {quoted(edit['removed'])}."


def _around(edit: Edit, middle: str) -> str:
    return " ".join(part for part in (edit["before"], middle, edit["after"]) if part)


def _edits(old: str, new: str) -> list[Edit]:
    """The runs of words that differ, word by word, so spacing and line breaks alone change
    nothing."""
    was, now = old.split(), new.split()
    matcher = difflib.SequenceMatcher(None, was, now, autojunk=False)
    return [
        Edit(
            before=" ".join(was[max(0, start - _AROUND) : start]),
            removed=_capped(was[start:end]),
            added=_capped(now[into:until]),
            after=" ".join(was[end : end + _AROUND]),
        )
        for kind, start, end, into, until in matcher.get_opcodes()
        if kind != "equal"
    ]


def _capped(words: list[str]) -> str:
    said = " ".join(words)
    return said if len(said) <= _MOST_CHARS else said[: _MOST_CHARS - 1] + "…"


def _text(context: dict[str, object]) -> str | None:
    """The document's whole text as a read kept it; None when it was cut short or unreadable."""
    resource = context.get("current_resource")
    if not isinstance(resource, dict):
        return None
    read = cast(dict[str, object], resource)
    text = read.get("text")
    return text if read.get("complete_text") is True and isinstance(text, str) else None
