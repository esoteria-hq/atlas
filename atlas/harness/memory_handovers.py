"""The memory upkeep's two hand-overs with the Rolodex reading (.scratch/atlas-memory/spec.md, The
Rolodex and Memory upkeep). In: what the reading found the user wrote themselves in their own
mail or Slack (`atlas.memory.handover`), shown to the upkeep's side call beside the user's
messages to Atlas, a learning resting on one of them learned from that email or Slack message.
Out: a fact about another person, company or group the user said to Atlas becomes a Rolodex note
left by the upkeep, the user's own words, which the next reading applies to their page as **You
said**.

Each source is read by one job: the upkeep reads the user's chats, Compose and card discussions
and never their inbox or Slack; the reading reads mail and Slack and never the chats
(docs/adr/2026-10-31-each-source-is-read-by-one-job.md).
"""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Any

from atlas.memory.daily import Learned, Said
from atlas.memory.evidence import said_words
from atlas.memory.handover import own_words_hold
from atlas.memory.store import KeptOut
from atlas.memory.upkeep import Learning
from atlas.store import rolodex_notes
from atlas.store.rolodex_notes import KINDS, NoteKind

# The most handed-over lines one pass reads, oldest first; the rest wait for the next pass.
HANDED_AT_ONCE = 30


def shown(handed: Learned, local: Callable[[float], datetime]) -> dict[str, Any]:
    """A handed-over line as the side call reads it: its id stands for the message."""
    return {
        "id": handed.id,
        "where": handed.said.where,
        "at": f"{local(handed.said.at.timestamp()):%A %Y-%m-%dT%H:%M}",
        "words": handed.said.words,
        "found": handed.learning,
    }


def said_in(handed: Learned | None, words: str, *, inferred: bool) -> Said | None:
    """What a learning resting on a handed-over line was learned from: the user's own email or
    Slack message, its words theirs, `inferred` when the upkeep read it from them rather than the
    user saying it outright. None when the line isn't one this pass read or the words aren't in
    it."""
    if handed is None or not own_words_hold(words, handed.said.words):
        return None
    return replace(handed.said, words=words, status="you_said", inferred=inferred)


def leave_notes(
    database: sqlite3.Connection,
    kept: Sequence[tuple[dict[str, Any], Learning]],
    *,
    kept_out: KeptOut,
    now: float,
) -> int:
    """Leave a Rolodex note for each learning about someone else scoped beyond the task at hand,
    whom the model named: the user's own words, left by the upkeep. None whose claim or words
    `kept_out` refuses (a detail the user's Vault holds), as the next reading would put it on a
    page. The same subject, kind and claim from the same message's words isn't noted again,
    so a pass run again after a crash leaves each once. How many it left."""
    left = 0
    for answered, learning in kept:
        about = str(answered.get("about") or "").strip()
        if learning.kind != "about_someone_else" or not about or learning.scope == "this_once":
            continue
        if kept_out([learning.line, learning.said.words]) is not None:
            continue
        said = learning.said
        source = f"{said_words('you', said.where)}, message {said.message_id}"
        kind: NoteKind = answered["about_kind"] if answered.get("about_kind") in KINDS else "person"
        about = about.removeprefix("[[").removesuffix("]]")
        if rolodex_notes.left_already(
            database,
            left_by="upkeep",
            source=source,
            words=said.words,
            about=about,
            kind=kind,
            claim=learning.line,
        ):
            continue
        rolodex_notes.leave(
            database,
            about=about,
            kind=kind,
            claim=learning.line,
            words=said.words,
            source=source,
            left_by="upkeep",
            now=now,
            session_id=said.session_id,
        )
        left += 1
    return left
