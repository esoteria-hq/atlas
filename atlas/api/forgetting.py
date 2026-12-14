"""Forget everything, the one path the app's button (`rep.forget`, `forget`) and
`atlas forget-everything` (`api.forget_command`, `forget_held`) both run, against the engine parts
it stops work through (`Engine`): the live engine's, or ones built offline while the engine is
stopped."""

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
from atlas.harness import plan_sign_outs
from atlas.memory import forget as memory_forget
from atlas.memory import your_voice
from atlas.proactive.schedules import clock_zone
from atlas.store import (
    forget_for_next_tester,
    forget_hold,
    lessons_review,
    memory_upkeep,
    skill_review,
)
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
    """Forget everything forgot every row but left their old bytes on the disk, or a step left
    something to finish (`Forgetting.not_finished`); the message says so for the user. Running it
    again finishes it."""


async def forget(engine: Engine) -> RepForgetResult:
    """Forget everything Atlas holds about the user and the people in their work: the memory first,
    so one that can't be read leaves everything as it was; then Your voice; then every store's
    words; then every session's frozen prompt is built again; last, the forgotten bytes come off
    the disk. No new work starts while it runs, and every background loop of `engine` is stopped
    until it ends. Running it again ends the same. Raises NotForgotten when another Forget
    everything holds the profile, the loops wouldn't stop or the memory can't be read;
    NotFinished when the forgotten bytes couldn't come off the disk or a step left something to
    finish."""
    with ExitStack() as held:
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
        skill_review.cut_off(engine.database, now=now, error=memory_upkeep.FORGOTTEN_DURING)
        with memory_upkeep.cut_off(engine.database, now=now):
            async with engine.loops.paused():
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
        also=(
            *plan_sign_outs.FORGETTING,
            *(forget_for_next_tester.FORGETTING if next_tester else ()),
        ),
    )
    engine.agent.rebuild_prompts()
    left: LeftOnDisk | None = None
    try:
        await asyncio.to_thread(off_the_disk)
    except LeftOnDisk as error:
        left = error
    if forgot.not_finished or left is not None:
        raise NotFinished(
            _not_finished(forgot.not_finished, left_on_disk=left is not None)
        ) from left
    return RepForgetResult(
        sessions=forgot.sessions, memory=held or voice, kept_left_out=forgot.kept_left_out
    )


def _not_finished(steps: list[str], *, left_on_disk: bool) -> str:
    """What Forget everything left, in the user's words: each step's own (`not_finished`), and
    the old copies still on the disk."""
    if not steps:
        return (
            "Atlas forgot everything, but couldn't yet wipe the old copies off this computer's"
            " disk. Run Forget everything again to finish."
        )
    disk = (
        " Atlas also couldn't yet wipe the old copies off this computer's disk."
        if left_on_disk
        else ""
    )
    return (
        f"Atlas forgot everything else. {' '.join(steps)}{disk} Run Forget everything again to"
        " finish."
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
