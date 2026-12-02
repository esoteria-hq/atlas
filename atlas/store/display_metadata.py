"""How a stored message is shown to the user, never sent to the model (`DisplayMetadata`): its
fields, how they are stored as JSON beside the message (`sessions`), and marking a private reply
sent."""

import json
import sqlite3
from dataclasses import asdict, dataclass, replace
from typing import Literal

from atlas.store.db import transaction

# The user's word on one of Atlas's replies: a thumbs up or a thumbs down. The wire's twin is
# `atlas.api.contracts.stored_sessions.ReplyRating`: the store may not import the API.
type Rating = Literal["up", "down"]


@dataclass(frozen=True)
class DisplayMetadata:
    """How the user is shown a message, never sent to the model; stored as JSON beside it."""

    # Assistant: the user stopped the reply here, or a correction cut its model call short.
    interrupted: bool = False
    # User: a correction the user sent while a run worked, shown inside that run's reply.
    out_of_band: bool = False
    # Tool: whether the call worked (None on any other message) and one line saying how it went.
    ok: bool | None = None
    summary: str = ""
    # Assistant: the user's rating of the reply this message starts (None: not rated). Kept on the
    # reply's first assistant message only.
    rating: Rating | None = None
    # Assistant: Atlas said it by itself, with no run (a renewal quote for the user's Atlas
    # mailboxes), so it starts a reply of its own.
    posted: bool = False
    # User: Atlas's own words, never the user's: what started a run (a change it noticed) or what
    # it read for one (a fresh read of the source). Recorded as no direction.
    from_atlas: bool = False
    # User: words for the model alone, a click on a chat card waking Atlas (Grok Bot's hidden
    # wake): the chat shows no message, and the reply it starts is one of its own.
    hidden: bool = False
    # Assistant: written by a run that talks only through SendToUser, so neither its words nor
    # its calls are shown; its SendToUser calls that worked are its messages
    # (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
    private: bool = False
    # Assistant, private: the run ended on these words without sending anything since its last
    # step, so they were sent as its message.
    sent: bool = False
    # User: the one emoji Atlas reacted to it with (`store.reactions`); None for none.
    reaction: str | None = None


def display_json(metadata: DisplayMetadata) -> str | None:
    """The fields the previous release reads, keeping its closed JSON shape compatible."""
    return _display_json(metadata, chat=False)


def chat_display_json(metadata: DisplayMetadata) -> str | None:
    """The new chat fields, stored apart so an older engine can still read every message."""
    return _display_json(metadata, chat=True)


_CHAT_FIELDS = frozenset({"private", "sent", "reaction"})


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
    return DisplayMetadata(**{**json.loads(stored or "{}"), **json.loads(chat_stored or "{}")})


_NOTHING_SHOWN = DisplayMetadata()


def mark_sent(connection: sqlite3.Connection, message_id: int) -> None:
    """The private assistant message `message_id`'s words were sent as Atlas's message."""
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
