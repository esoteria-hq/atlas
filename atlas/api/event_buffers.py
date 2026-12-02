"""A session's event buffers: what each client's socket has yet to be sent (`Outbox`) and a
session's latest events, kept for replay (`RecentEvents`), with their bounds (`EventBuffers`).

The bounded outbox per client follows the mailboxes of Hermes's `FanoutTransport`
(`tui_gateway/transport.py`).
"""

import asyncio
from collections import deque
from dataclasses import dataclass

from pydantic import BaseModel

from atlas.api.contracts.rpc import EventParams

_MIB = 1024 * 1024


@dataclass(frozen=True)
class EventBuffers:
    """How many events, and how many bytes of them, each buffer holds at most.

    A session keeps its latest events for replay, dropping the oldest first. Past
    `replay_sessions` live sessions or `replay_total_bytes` across their buffers, the idle ones
    (no run going, no client attached) are dropped, least recently used first. A client's
    outbox holds the events not yet written to its socket; a client further behind than that is
    disconnected, and catches up by replay when it reconnects.
    """

    replay_events: int = 512
    replay_bytes: int = 4 * _MIB
    replay_sessions: int = 64
    replay_total_bytes: int = 64 * _MIB
    outbox_events: int = 256
    outbox_bytes: int = 4 * _MIB


class Outbox:
    """Frames for one WebSocket, written in exactly the order they were sent.

    Answers always queue. Events count against the outbox's bound, and the event that would pass
    it overflows the outbox: what is queued is dropped, nothing more is taken, and `next_frame`
    returns None so the socket is closed. A snapshot (a chat's turn state) is outside the bound:
    a newer one of the same key takes the place of one still waiting, so a slow client holds one
    of each.
    """

    def __init__(self, buffers: EventBuffers) -> None:
        self._max_events = buffers.outbox_events
        self._max_bytes = buffers.outbox_bytes
        # Each frame with its size in bytes, or None for an answer or a snapshot, which the bound
        # leaves out; and a snapshot's key.
        self._frames: deque[tuple[str, int | None, str | None]] = deque()
        self._events = 0
        self._bytes = 0
        self._ready = asyncio.Event()
        self.overflowed = False

    def send(self, frame: BaseModel) -> None:
        """Queue a request's answer."""
        self._put(frame.model_dump_json(), None)

    def send_event(self, frame: str) -> None:
        """Queue a session event, already serialized; past the bound the outbox overflows."""
        size = len(frame.encode())
        if self._events >= self._max_events or self._bytes + size > self._max_bytes:
            self.overflowed = True
            self._frames.clear()
            self._ready.set()
            return
        self._events += 1
        self._bytes += size
        self._put(frame, size)

    def send_snapshot(self, key: str, frame: str) -> None:
        """Queue the latest snapshot under `key`, already serialized, after what is queued: one
        of the same key still waiting is dropped for it."""
        if any(waiting == key for _, _, waiting in self._frames):
            self._frames = deque(queued for queued in self._frames if queued[2] != key)
        self._put(frame, None, key)

    async def next_frame(self) -> str | None:
        """The next frame to write, once there is one; None once the outbox has overflowed."""
        while not self._frames and not self.overflowed:
            self._ready.clear()
            await self._ready.wait()
        if self.overflowed:
            return None
        frame, size, _ = self._frames.popleft()
        if size is not None:
            self._events -= 1
            self._bytes -= size
        return frame

    def _put(self, frame: str, size: int | None, snapshot: str | None = None) -> None:
        if not self.overflowed:
            self._frames.append((frame, size, snapshot))
            self._ready.set()


class RecentEvents:
    """A session's latest events, oldest dropped first once over the count or byte bound."""

    def __init__(self, buffers: EventBuffers, dropped_through: int) -> None:
        self._max_events = buffers.replay_events
        self._max_bytes = buffers.replay_bytes
        self._events: deque[tuple[EventParams, int]] = deque()
        self.bytes = 0
        # Every event numbered up to here may be gone.
        self._dropped_through = dropped_through

    def add(self, event: EventParams, size: int) -> None:
        if size > self._max_bytes:
            self._dropped_through = event.seq
            return
        self._events.append((event, size))
        self.bytes += size
        while len(self._events) > self._max_events or self.bytes > self._max_bytes:
            dropped, dropped_size = self._events.popleft()
            self.bytes -= dropped_size
            self._dropped_through = dropped.seq

    def since(self, last_seen: int, latest_seq: int) -> list[EventParams] | None:
        if not self._dropped_through <= last_seen <= latest_seq:
            return None
        return [event for event, _ in self._events if event.seq > last_seen]
