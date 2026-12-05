"""Forget everything, the one path the app's button (`rep.forget`, `forget`) and
`atlas forget-everything` (`api.forget_command`, `forget_held`) both run, against the engine parts
it stops work through (`Engine`): the live engine's, or ones built offline while the engine is
stopped. With `next_tester`, which only the command asks for, Atlas's own past work and every
brief and file it made go too (`store.forget_for_next_tester`)."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from contextlib import ExitStack, contextmanager
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from atlas import config
from atlas.api import routines
from atlas.api.background_loops import BackgroundLoops, NotStopped
from atlas.api.contracts.rep import RepForgetResult  # allow-word: rep - the wire module's name
from atlas.api.contracts.routines import RoutineActionParams
from atlas.api.live_sessions import LiveSessions
from atlas.api.task_cleanup import forget_session
from atlas.connections.reach import Using
from atlas.memory import forget as memory_forget
from atlas.memory import your_voice
from atlas.proactive.schedules import clock_zone
from atlas.store import forget_for_next_tester, forget_hold, lessons_review, memory_upkeep
from atlas.store.forget_everything import LeftOnDisk, forget_everything, off_the_disk


class Learning(Protocol):
    async def aclose(self) -> None:
        """Stop a learning of Your voice still going."""
        ...


class Engine(routines.RunConnection, Protocol):
    """What Forget everything stops work through: the database, the Agent, the live sessions, the
    background loops, Your voice's learning and the accounts' clock, providers and cloud
    computer. The engine's socket connection (`RpcConnection`) is one."""

    @property
    def sessions(self) -> LiveSessions: ...
    @property
    def loops(self) -> BackgroundLoops: ...
    @property
    def your_voice(self) -> Learning: ...


class NotForgotten(RuntimeError):
    """Forget everything didn't run, so nothing changed; the message says why for the user."""


class NotFinished(RuntimeError):
    """Forget everything forgot every row but left their old bytes on the disk; the message says
    so for the user. Running it again finishes it."""


async def forget(engine: Engine) -> RepForgetResult:
    """Forget everything Atlas holds about the user and the people in their work. The memory
    first (USER.md, MEMORY.md, their drift copies and the log), so one that can't be read leaves
    everything as it was; then Your voice; then every store's words, in the store
    (`store.forget_everything`, each table's fate in `store.forget_everything_tables`), the engine
    stopping the work they name; then every session left has its frozen prompt built again, so
    none keeps a copy of the memory or the Rolodex's index; last, the forgotten bytes come off
    the disk (`store.forget_everything.off_the_disk`). Running it again ends the same. No
    new work starts while it runs (`holding`, in every process of the profile): what comes
    meanwhile waits and starts once it ends, a keyed request among it
    (`RequestsGoing.forgetting`); every background loop of `engine` is stopped where it waits
    until it ends (`BackgroundLoops.paused`), and Your voice's learning going is stopped; the
    memory upkeep's pass waiting on its model is cut off, keeps nothing, and is due again after.
    Raises NotForgotten when another Forget everything holds the profile, the loops wouldn't stop
    or the memory can't be read; NotFinished when the forgotten bytes couldn't come off the
    disk."""
    with ExitStack() as held:
        # Taken off the event loop: it may wait a moment for work asking whether it may start.
        await asyncio.to_thread(held.enter_context, holding())
        return await forget_held(engine, next_tester=False)


@contextmanager
def holding() -> Generator[None]:
    """Forget everything's hold on new work in every process of the profile (`forget_hold`).
    Raises NotForgotten when another Forget everything holds it."""
    try:
        with forget_hold.holding():
            yield
    except forget_hold.AlreadyHeld as error:
        raise NotForgotten(str(error)) from error


async def forget_held(engine: Engine, *, next_tester: bool) -> RepForgetResult:
    """`forget`, its caller already holding Forget everything's hold (`holding`); with
    `next_tester`, Atlas's own past work and every brief and file it made go too
    (`store.forget_for_next_tester`)."""
    try:
        now = engine.accounts.clock().timestamp()
        lessons_review.cut_off(engine.database, now=now, error=memory_upkeep.FORGOTTEN_DURING)
        with memory_upkeep.cut_off(engine.database, now=now):
            async with engine.loops.paused():
                # A learning going would save a voice from the drafts about to go.
                await engine.your_voice.aclose()
                async with engine.sessions.requests_going.forgetting():
                    return await _forget(engine, next_tester=next_tester)
    except NotStopped as error:
        raise NotForgotten(
            "Forget everything couldn't stop Atlas's background work, so nothing was forgotten. "
            "Try again shortly."
        ) from error


async def _forget(engine: Engine, *, next_tester: bool) -> RepForgetResult:
    try:
        held = memory_forget.forget_all()
    except RuntimeError as error:
        raise NotForgotten(str(error)) from error
    voice = your_voice.forget()
    now = engine.accounts.clock().timestamp()
    forgot = await forget_everything(
        engine.database,
        Stopping(engine, now),
        now=now,
        today=datetime.fromtimestamp(now, ZoneInfo(clock_zone(None))).date(),
        profile=config.profile_name(),
        also=forget_for_next_tester.FORGETTING if next_tester else (),
    )
    engine.agent.rebuild_prompts()
    try:
        await asyncio.to_thread(off_the_disk)
    except LeftOnDisk as error:
        raise NotFinished(
            "Atlas forgot everything, but couldn't yet wipe the old copies off this computer's "
            "disk. Run Forget everything again to finish."
        ) from error
    return RepForgetResult(
        sessions=forgot.sessions, memory=held or voice, kept_left_out=forgot.kept_left_out
    )


class Stopping:
    """The engine's part of Forget everything: a session goes as the user's Delete takes it, its
    work stopped first; a routine as `routine.delete` deletes it."""

    def __init__(self, engine: Engine, now: float) -> None:
        self._engine = engine
        self._now = now
        self._using = Using(engine.database, engine.accounts.providers, engine.accounts.clock)

    async def forget_session(self, session_id: str) -> None:
        await forget_session(
            self._engine.database,
            self._engine.agent,
            self._engine.sessions,
            self._engine.accounts.cloud_computer,
            session_id,
            self._now,
            using=self._using,
        )

    async def delete_routine(self, routine_id: str) -> None:
        await routines.delete(self._engine, RoutineActionParams(routine_id=routine_id))
