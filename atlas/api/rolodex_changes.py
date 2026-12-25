"""rolodex.changed: each client that has read the Rolodex on its socket hears it whenever the
Rolodex changes, whoever changed it."""

import asyncio
import contextlib

from atlas.api.background_loops import BackgroundLoops, passed
from atlas.api.contracts.registry import event_name
from atlas.api.contracts.rolodex_pages import RolodexChangedPayload
from atlas.api.contracts.rpc import ProfileEventFrame, ProfileEventParams
from atlas.api.event_buffers import Outbox
from atlas.store import rolodex_pages

_CHANGED = RolodexChangedPayload()


class RolodexFollowers:
    """The clients following the Rolodex, each by its outbox, and the change count they last
    heard of. While anyone follows, a loop under `loops`' supervision (`rolodex_changes`) looks
    every `check_every` seconds."""

    def __init__(self, loops: BackgroundLoops, *, check_every: float) -> None:
        self._loops = loops
        self._check_every = check_every
        self._outboxes: set[Outbox] = set()
        self._heard: str | None = None
        self._watching: asyncio.Task[None] | None = None

    def follow(self, outbox: Outbox) -> None:
        """The client has just read the Rolodex: it hears of every change from now on. Called on
        the event loop."""
        if not self._outboxes:
            self._heard = self._count()
            self._watching = self._loops.start("rolodex_changes", self._watch)
        self._outboxes.add(outbox)

    def leave(self, outbox: Outbox) -> None:
        """The client's socket is gone."""
        self._outboxes.discard(outbox)
        if not self._outboxes and self._watching is not None:
            self._watching.cancel()
            self._watching = None

    def check(self) -> None:
        """Send rolodex.changed to every follower if the Rolodex changed since they last heard."""
        if not self._outboxes:
            return
        self._notify_if_changed(self._count())

    async def _check_async(self) -> None:
        if not self._outboxes:
            return
        count = await asyncio.to_thread(self._count)
        self._notify_if_changed(count)

    def _notify_if_changed(self, count: str | None) -> None:
        if not self._outboxes or count == self._heard:
            return
        self._heard = count
        params = ProfileEventParams(type=event_name(_CHANGED), payload=_CHANGED.model_dump())
        frame = ProfileEventFrame(params=params).model_dump_json()
        for outbox in list(self._outboxes):
            outbox.send_event(frame)

    def _count(self) -> str | None:
        return rolodex_pages.head()

    async def aclose(self) -> None:
        if self._watching is not None:
            self._watching.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._watching

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(self._check_every)  # noqa: TID251 - a fixed-interval poll; tests count its passes
            await self._check_async()
            passed()
