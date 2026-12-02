"""Each live session's event numbering, kept in the profile's database so it outlives the engine
process: after a restart a session numbers on from where it was, and never gives a number twice.

Writing every event's number would be a write per streamed word, so numbers are reserved ahead
in blocks: an engine that stops without closing leaves only a reservation, and the next engine
numbers on past it, so a client holding any number it gave reloads (a real gap). An engine that
closes a session writes its last number, and the next engine numbers on from exactly there.
"""

import sqlite3
import uuid
from dataclasses import dataclass

# How many numbers one write reserves: a session writes once per this many events.
RESERVED_AHEAD = 1024


@dataclass(frozen=True)
class Numbering:
    """A session's numbering as an engine opens it: `epoch` names it, and its events go on after
    `latest_seq`, every number up to which may already have been given."""

    epoch: str
    latest_seq: int


class StoredEventNumbers:
    """The numbering of every session, in the profile's database (`event_numbers`)."""

    def __init__(self, database: sqlite3.Connection) -> None:
        self._database = database

    def opened(self, session_id: str) -> Numbering:
        """The session's numbering, started at 0 under a new epoch the first time it is opened."""
        row = self._database.execute(
            "SELECT epoch, reserved_through, closed_at FROM event_numbers WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if row is not None:
            epoch, reserved_through, closed_at = row
            return Numbering(epoch, reserved_through if closed_at is None else closed_at)
        epoch = uuid.uuid4().hex
        self._database.execute(
            "INSERT INTO event_numbers (session_id, epoch, reserved_through, closed_at) "
            "VALUES (?, ?, 0, 0)",
            (session_id, epoch),
        )
        return Numbering(epoch, 0)

    def reserve(self, session_id: str, seq: int) -> int:
        """Reserve numbers from `seq` on, before the event numbered `seq` goes out; returns the
        last number reserved. The session is no longer closed."""
        through = seq + RESERVED_AHEAD - 1
        self._database.execute(
            "UPDATE event_numbers SET reserved_through = ?, closed_at = NULL WHERE session_id = ?",
            (through, session_id),
        )
        return through

    def closed(self, session_id: str, latest_seq: int) -> None:
        """This engine gives the session no more numbers: the next one numbers on from
        `latest_seq`."""
        self._database.execute(
            "UPDATE event_numbers SET reserved_through = ?, closed_at = ? WHERE session_id = ?",
            (latest_seq, latest_seq, session_id),
        )

    def forget(self, session_id: str) -> None:
        """The session is gone: a session opened again under its id starts a new numbering."""
        self._database.execute("DELETE FROM event_numbers WHERE session_id = ?", (session_id,))
