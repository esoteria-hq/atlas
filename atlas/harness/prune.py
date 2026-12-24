"""Compression's free first pass (Hermes's `_prune_old_tool_results`, agent/context_compressor.py):
before anything is summarized, old tool results and stale historical notes are pruned, with no
model call."""

import logging
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from atlas.browser_state import browser_tools
from atlas.harness.browser_history import pruned_result as browser_result
from atlas.source_refs import capture_sources
from atlas.store import saved_results
from atlas.store.db import transaction
from atlas.store.sessions import Message, StoredMessage, set_model_texts
from atlas.text_security import redact
from atlas.tool_names import current_name

logger = logging.getLogger(__name__)

LONG_CHARS = 200


@dataclass(frozen=True)
class PrunePlan:
    """One free pruning pass over older messages: shortened tool outputs, message ids whose stale
    notes are cleared, and total characters removed."""

    texts: tuple[tuple[int, str], ...]
    note_ids: tuple[int, ...]
    saved_chars: int

    @property
    def empty(self) -> bool:
        return not self.texts and not self.note_ids


def pruned(
    session_id: str,
    older: Sequence[StoredMessage],
    later: Sequence[StoredMessage],
    *,
    now: float,
    browser_history: bool = False,
) -> list[tuple[int, str]]:
    """What each of `older`'s tool results reads as once pruned (its id and its new model text),
    leaving out those that stay as they are."""
    sent = [(stored, _model_text(stored)) for stored in [*older, *later]]
    browser = browser_tools() if browser_history else frozenset[str]()
    shorter: list[tuple[int, str]] = []
    for index, (stored, text) in enumerate(sent[: len(older)]):
        message = stored.message
        if message.role != "tool" or len(text) <= LONG_CHARS:
            continue
        if current_name(message.tool_name or "") in browser:
            if retained := browser_result(session_id, message, now=now):
                shorter.append((stored.id, retained))
            continue
        repeat = next(
            (
                other.message.tool_call_id
                for other, later_text in reversed(sent[index + 1 :])
                if other.message.role == "tool" and later_text == text
            ),
            None,
        )
        if repeat:
            shorter.append((stored.id, f"Same output as the later call {repeat}."))
            continue
        try:
            with capture_sources(initial=message.source_refs):
                saved = saved_results.save(
                    session_id,
                    f"tool result {message.tool_call_id}",
                    redact(message.content),
                    now=now,
                )
        except OSError:
            logger.exception("couldn't save the result of %s", message.tool_call_id)
            continue
        tool = message.tool_name or "The tool"
        shorter.append(
            (
                stored.id,
                f"{tool} returned {len(message.content):,} characters"
                f" (saved as {saved_results.saved_path(saved.name)})",
            )
        )
    return shorter


def note_chars(message: Message) -> int:
    """How many characters of stored notes are attached to `message`."""
    return sum(len(note.evidence) + len(note.trusted) + len(note.news) for note in message.notes)


def _pruned_note_ids(older: Sequence[StoredMessage]) -> list[int]:
    """Message ids in `older` carrying stale historical `StoredNote`s to drop on pruning."""
    return [stored.id for stored in older if stored.message.notes]


def saves_chars(
    older: Sequence[StoredMessage],
    shorter: Sequence[tuple[int, str]],
    pruned_notes: Sequence[int] = (),
) -> int:
    """How many characters of model text and stale notes the pruned pass takes out."""
    texts = {stored.id: _model_text(stored) for stored in older}
    notes = {stored.id: note_chars(stored.message) for stored in older}
    saved = sum(len(texts[message_id]) - len(text) for message_id, text in shorter)
    saved += sum(
        notes[message_id] for message_id in dict.fromkeys(pruned_notes) if message_id in notes
    )
    return saved


def plan_prune(
    session_id: str,
    older: Sequence[StoredMessage],
    later: Sequence[StoredMessage],
    *,
    now: float,
    browser_history: bool = False,
) -> PrunePlan:
    """Compute shortened tool texts and stale note ids to clear from `older` without touching
    `later`."""
    shorter = tuple(pruned(session_id, older, later, now=now, browser_history=browser_history))
    dropped_notes = tuple(_pruned_note_ids(older))
    return PrunePlan(
        texts=shorter,
        note_ids=dropped_notes,
        saved_chars=saves_chars(older, shorter, dropped_notes),
    )


def _clear_message_notes(
    connection: sqlite3.Connection, session_id: str, message_ids: Sequence[int]
) -> None:
    """Delete stored notes attached to active `message_ids` in `session_id`."""
    ids = list(dict.fromkeys(message_ids))
    if not ids:
        return
    with transaction(connection):
        for start in range(0, len(ids), 500):
            chunk = ids[start : start + 500]
            marks = ",".join("?" * len(chunk))
            connection.execute(
                "DELETE FROM message_notes WHERE message_id IN ("
                f"SELECT id FROM messages WHERE session_id = ? AND active = 1 AND id IN ({marks})"
                ")",
                (session_id, *chunk),
            )


def apply_prune(connection: sqlite3.Connection, session_id: str, planned: PrunePlan) -> None:
    """Persist a `PrunePlan`'s shortened model texts and cleared notes in one transaction."""
    with transaction(connection):
        if planned.texts:
            set_model_texts(connection, session_id, planned.texts)
        if planned.note_ids:
            _clear_message_notes(connection, session_id, planned.note_ids)


def _model_text(stored: StoredMessage) -> str:
    message = stored.message
    return message.content if message.api_content is None else message.api_content
