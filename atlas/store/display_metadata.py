"""How a stored message is shown to the user, never sent to the model (`DisplayMetadata`)."""

import json
import sqlite3
from dataclasses import asdict, dataclass, replace
from typing import Literal, cast

from atlas.store.db import transaction

type Rating = Literal["up", "down"]


@dataclass(frozen=True)
class DisplayMetadata:
    interrupted: bool = False
    out_of_band: bool = False
    ok: bool | None = None
    summary: str = ""
    rating: Rating | None = None
    posted: bool = False
    from_atlas: bool = False
    hidden: bool = False
    # Shown only through SendToUser (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
    private: bool = False
    sent: bool = False
    reaction: str | None = None
    execution_id: str | None = None
    thoughts: tuple[str, ...] = ()
    thought_seconds: float | None = None


def display_json(metadata: DisplayMetadata) -> str | None:
    """The fields the previous release reads, keeping its closed JSON shape compatible."""
    return _display_json(metadata, chat=False)


def chat_display_json(metadata: DisplayMetadata) -> str | None:
    """The chat fields, stored apart so an older engine can still read every message."""
    return _display_json(metadata, chat=True)


_CHAT_FIELDS = frozenset(
    {"private", "sent", "reaction", "execution_id", "thoughts", "thought_seconds"}
)


def _display_json(metadata: DisplayMetadata, *, chat: bool) -> str | None:
    shown = {
        name: value
        for name, value in asdict(metadata).items()
        if (name in _CHAT_FIELDS) == chat and value != getattr(_NOTHING_SHOWN, name)
    }
    return json.dumps(shown, ensure_ascii=False) if shown else None


def display_of(stored: str | None, chat_stored: str | None = None) -> DisplayMetadata:
    """The metadata stored beside a message; the defaults when nothing is."""
    if not stored and not chat_stored:
        return _NOTHING_SHOWN
    merged = {**json.loads(stored or "{}"), **json.loads(chat_stored or "{}")}
    if isinstance(thoughts := merged.get("thoughts"), list):
        merged["thoughts"] = tuple(str(item) for item in cast(list[object], thoughts))
    return DisplayMetadata(**merged)


_NOTHING_SHOWN = DisplayMetadata()


def mark_sent(connection: sqlite3.Connection, message_id: int) -> None:
    with transaction(connection):
        row = connection.execute(
            "SELECT display_metadata,chat_display_metadata FROM messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        if row is not None:
            connection.execute(
                "UPDATE messages SET chat_display_metadata = ? WHERE id = ?",
                (chat_display_json(replace(display_of(*row), sent=True)), message_id),
            )


def attach_card(connection: sqlite3.Connection, message_id: int, execution_id: str) -> None:
    """Record the execution card attached to a user message so session.history restores it."""
    with transaction(connection):
        row = connection.execute(
            "SELECT display_metadata,chat_display_metadata FROM messages WHERE id = ?",
            (message_id,),
        ).fetchone()
        if row is not None:
            connection.execute(
                "UPDATE messages SET chat_display_metadata = ? WHERE id = ?",
                (
                    chat_display_json(replace(display_of(*row), execution_id=execution_id)),
                    message_id,
                ),
            )
