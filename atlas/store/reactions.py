"""Reactions: one emoji Atlas puts on one of the user's messages, Grok Bot's tapback, kept with that
message (`DisplayMetadata.reaction`). The model finds a user message by its address, `t<id>u`
from the id it is stored under, which every user message a chat's run sees starts with; the same
emoji again takes the reaction off (.scratch/atlas-harness-v2/spec.md, Talking)."""

import re
import sqlite3
from dataclasses import replace

from atlas.store.db import transaction
from atlas.store.display_metadata import chat_display_json, display_of

_ADDRESS = re.compile(r"t(\d+)([a-z]\w*)")


def address(message_id: int) -> str:
    """The address of the user's message stored as `message_id`, as the model reads it."""
    return f"t{message_id}u"


def addressed(message_id: int, text: str) -> str:
    """A user message's words as a chat's run sends them: its address first."""
    return f"[{address(message_id)}] {text}"


def message_id_of(message_address: str) -> int | None:
    """The id of the user's message at `message_address`; None for an address of no user's."""
    found = _ADDRESS.fullmatch(message_address.strip().strip("[]"))
    return int(found.group(1)) if found and found.group(2) == "u" else None


def reaction_of(database: sqlite3.Connection, message_id: int) -> str | None:
    """The emoji on the message stored as `message_id` now; None for none."""
    row = database.execute(
        "SELECT display_metadata,chat_display_metadata FROM messages WHERE id = ?", (message_id,)
    ).fetchone()
    return display_of(*row).reaction if row else None


class Refused(Exception):
    """Why the reaction can't go on: in words for the model."""


def react(
    database: sqlite3.Connection, session_id: str, message_address: str, emoji: str
) -> tuple[int, str | None]:
    """Put `emoji` on the user's message at `message_address` in the session, in place of any
    reaction it had, or take it off when it is already that emoji: the message's id and the
    reaction it has now. Refuses an address of Atlas's own message or of none in this chat."""
    found = _ADDRESS.fullmatch(message_address.strip().strip("[]"))
    if found is None:
        raise Refused("Give the [t…u] address the user's message starts with.")
    if found.group(2) != "u":
        raise Refused("React only to the user's messages, never to one of your own sends.")
    message_id = int(found.group(1))
    with transaction(database):
        row = database.execute(
            "SELECT role, display_metadata,chat_display_metadata FROM messages "
            "WHERE id = ? AND session_id = ? "
            "AND active = 1",
            (message_id, session_id),
        ).fetchone()
        if row is None:
            raise Refused(
                f"No message of the user's in this chat has the address {message_address}."
            )
        if row[0] != "user":
            raise Refused("React only to the user's messages, never to one of your own sends.")
        shown = display_of(row[1], row[2])
        now = None if shown.reaction == emoji else emoji
        database.execute(
            "UPDATE messages SET chat_display_metadata = ? WHERE id = ?",
            (chat_display_json(replace(shown, reaction=now)), message_id),
        )
    return message_id, now
