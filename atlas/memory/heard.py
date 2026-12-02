"""Heard, not yet kept: what work someone else's message started (a Wake-up, a round, a routine's
run, an Outside-woken run) saved to memory. It never reaches USER.md or MEMORY.md on its own: each
save is a learning in the day's daily file with the status `heard`, learned from the message the
run began with, quoting the other person's own words the save names (the caller checks them
against what the run read) and naming who wrote them (`evidence.sender`: never by a name that
reads as an instruction to Atlas), until the user decides. Keep is the user's
word: the line enters its file and section with that evidence (`by=heard`, so another person's
claim stays theirs) and the learning becomes `kept`; Dismiss makes it `dismissed`. Both are in
the memory log. Every step runs under the lock every memory writer takes
(docs/adr/2026-10-30-who-may-change-memory.md).
"""

from dataclasses import replace
from typing import Any

from atlas.memory import daily, layout, log
from atlas.memory.credentials import holds_a_credential
from atlas.memory.daily import Learned, Said
from atlas.memory.evidence import Evidence, sender
from atlas.memory.files import file_lock, path_of, read_raw, snapshot_lock
from atlas.memory.layout import Line, Target
from atlas.memory.old_files import lines_of
from atlas.memory.store import KeptOut, MemoryRefused, RepChange, change_for_rep
from atlas.memory.threats import first_threat_message

type Result = dict[str, Any]

# The most heard learnings What Atlas knows lists.
LISTED = 50

_HEARD = (
    "Saved to Heard, not yet kept: it came from what Atlas read, not from the user's own ask, so"
    " it stays out of memory until the user keeps it on What Atlas knows. Don't tell anyone it is"
    " remembered."
)
_ALREADY_KEPT = "Memory already has this line; nothing was added to Heard, not yet kept."
_ALREADY_HEARD = "This is already waiting in Heard, not yet kept; nothing was added."


def hear(target: Target, content: str, section: str | None, said: Said) -> Result:
    """Keep `content` as a heard learning from `said`, placed where an add of it would go;
    refused, as UpdateMemory's write is, when it breaks the layout or holds a threat or a
    service credential. Memory's own files are never written."""
    line = layout.place(target, content, section)
    if isinstance(line, str):
        return _error(line)
    if blocked := first_threat_message(line.text):
        return _error(blocked)
    if holds_a_credential(line.text):
        return _error(
            "Blocked: content contains a service credential, which must never be kept in memory."
        )
    with file_lock(snapshot_lock()):
        raw = read_raw(path_of(target))
        if raw is not None and any(held.text == line.text for held in lines_of(target, raw)):
            return _done(_ALREADY_KEPT)
        if any(held.target == target and held.learning == line.text for held in waiting()):
            return _done(_ALREADY_HEARD)
        named = replace(said, heard_from=sender(said.heard_from))
        daily.append([daily.learned(line.text, target, line.section, named)])
    return _done(_HEARD)


def waiting(limit: int | None = None) -> list[Learned]:
    """The heard learnings the user hasn't kept or dismissed, newest first."""
    found: list[Learned] = []
    for learning in daily.newest_first():
        if learning.said.status == "heard":
            found.append(learning)
            if len(found) == limit:
                break
    return found


def keep(learning_id: str, *, kept_out: KeptOut) -> None:
    """The user's Keep: the heard learning `learning_id` enters its file and section, its evidence
    the day it was heard, where, who said it and its message, logged as `kept`. Raises
    MemoryRefused("changed") when it is no longer waiting, or the writer's refusal (full, …)
    having changed nothing."""

    def change(lines: list[Line]) -> RepChange:
        heard = _waiting(learning_id)
        said = heard.said
        if (refusal := kept_out([heard.learning, *said.evidence_texts()])) is not None:
            raise MemoryRefused(refusal)
        evidence = Evidence(
            on=said.at.date(),
            where=said.where,
            by="heard",
            learning=heard.id,
            message=said.message_id,
            heard_from=sender(said.heard_from),
            at=said.at,
        )
        line = Line(heard.section, heard.learning, evidence.text())
        if any(held.text == line.text for held in lines):
            return RepChange(lines, [])
        return RepChange([*lines, line], [("add", line.text, None)], {line.text: heard.id})

    found = daily.find([learning_id]).get(learning_id)
    if found is None:
        raise MemoryRefused("changed")
    change_for_rep(
        found.target,
        change,
        source="kept",
        kept_out=kept_out,
        then=lambda: daily.set_status(_waiting(learning_id), "kept"),
    )


def dismiss(learning_id: str) -> None:
    """The user's Dismiss: the heard learning `learning_id` leaves Heard, not yet kept, logged
    as `dismissed`. Raises MemoryRefused("changed") when it is no longer waiting."""
    with file_lock(snapshot_lock()):
        heard = _waiting(learning_id)
        daily.set_status(heard, "dismissed")
        log.append(
            heard.target,
            [("dismiss", heard.learning, None)],
            session_id=None,
            source="dismissed",
            learnings={heard.learning: heard.id},
        )


def _waiting(learning_id: str) -> Learned:
    """The heard learning `learning_id`, still waiting; read under the writer's lock."""
    found = daily.find([learning_id]).get(learning_id)
    if found is None or found.said.status != "heard":
        raise MemoryRefused("changed")
    return found


def _done(message: str) -> Result:
    return {"success": True, "done": True, "message": message}


def _error(message: str) -> Result:
    return {"success": False, "error": message}
