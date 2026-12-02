"""Wake transport and authoritative reconciliation before ordinary requests are retried, the early
wake and what it answers a presence report, and reads that never wake."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, cast

import httpx

from atlas.computer_lifecycle import WAKING, ComputerLifecycle, PresenceAnswer
from atlas.integrations.cloud_computer_answers import NOT_ANSWERING, CloudComputerError, asleep
from atlas.integrations.cloud_computer_timings import phase
from atlas.integrations.cloud_computer_types import ComputerUpdate, Listener
from atlas.integrations.machine_broker import ComputerUsage, UsageUnavailable, Waker, Waking

logger = logging.getLogger(__name__)

type RecoveryAuthority = Callable[[list[str]], list[dict[str, Any]]]

_ASLEEP = "The cloud computer is asleep; this read doesn't wake it. Try again while it's awake."

# How long a presence report lasts: Grok Bot's typing lifetime, 60 s
# (~/code/atlas-studies/grokbot/changelog/trace-D.md:124-129), the desktop's once a minute.
_PRESENCE_LASTS = 60.0

# What the early wake answers a presence report, by the stage it found: a stage on the way to
# ready is woken now, or in flight when a start was already under way.
_PRESENCE_ANSWERS: dict[ComputerLifecycle, PresenceAnswer] = {
    "ready": PresenceAnswer("none", "awake"),
    "sleeping": PresenceAnswer("refused", "unavailable"),
    "out_of_hours": PresenceAnswer("refused", "out_of_hours"),
    "unavailable": PresenceAnswer("refused", "unavailable"),
    "starting": PresenceAnswer("woken", "starting"),
    "recovering": PresenceAnswer("woken", "recovering"),
    "updating": PresenceAnswer("woken", "updating"),
}


class MachineWake:
    def __init__(
        self,
        http: httpx.AsyncClient,
        waker: Waker | None,
        wait: Callable[[float], Awaitable[None]],
        tell: Listener,
        recovered: Callable[[], None],
        # real clock: a default a test replaces, for time limits and caches
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http, self._waker, self._wait = http, waker, wait
        self._tell, self._recovered, self._clock = tell, recovered, clock
        self._awake_at: float | None = None
        self.admission: Callable[[ComputerUsage], None] | None = None
        self.authority: RecoveryAuthority | None = None
        self._woken: list[Callable[[], None]] = []
        # The early wake under way: asking the broker (`_early`), then following a start it set off.
        self._ahead: asyncio.Task[object] | None = None
        # How often the machine broker was seen starting the cloud computer, counted as a wake
        # first finds it starting: its release changes only across a start.
        self.starts = 0
        # The state the machine broker's last wake, or status an early wake followed, gave.
        self._state: ComputerLifecycle | None = None
        # When a presence report last asked the machine broker, and what it answered.
        self._presence: tuple[float, PresenceAnswer] | None = None
        # How many steps' wakes are following a start to ready now (`_ready`).
        self._readying = 0

    @property
    def enabled(self) -> bool:
        return self._waker is not None

    def when_woken(self, told: Callable[[], None]) -> None:
        """Tell `told` each time the machine broker says the cloud computer is ready: to a step's
        wake, an early wake or the line it follows (`follow`)."""
        self._woken.append(told)

    def invalidate(self) -> None:
        self._awake_at = None

    async def usage(self) -> ComputerUsage | None:
        usage = await self._waker.usage() if self._waker else None
        return usage if isinstance(usage, ComputerUsage) else None

    async def status(self, session_id: str | None) -> None:
        """Tell `session_id` the stage the machine broker's status read gives, never waking the
        cloud computer. While a wake of the engine's own follows a start, a read that says
        sleeping has met the machine booted still holding the idle sleep it went to sleep with,
        which the wake releases at its next ask: the session hears the start's stage instead."""
        if self._waker is not None and session_id is not None:
            status = await self._waker.status()
            if status.state == "sleeping" and (stage := self._start_followed()) is not None:
                status = Waking(stage)
            self._tell(session_id, ComputerUpdate(status.state, reason=status.reason or None))

    def _start_followed(self) -> ComputerLifecycle | None:
        """The stage of the start a wake of the engine's own (a step's, or the early wake)
        follows now; None when none does."""
        under_way = self._readying > 0 or self._waking_ahead()
        return self._state if under_way and self._state in WAKING else None

    async def read_awake(self, path: str, body: dict[str, Any] | None = None) -> httpx.Response:
        """GET `path` (POST `body` to it, for a read that names what it reads) only while the
        cloud computer is awake, never waking it or waiting for it: CloudComputerError, in plain
        words, while the machine broker says it isn't awake or it doesn't answer within moments."""
        if self._waker is not None:
            status = await self._waker.status()
            if status.state in {"sleeping", "recovering"}:
                raise CloudComputerError(_ASLEEP)
            if status.state != "ready":
                raise CloudComputerError(status.reason or f"The cloud computer is {status.state}.")
        try:
            response = await (
                self._http.get(path, timeout=5)
                if body is None
                else self._http.post(path, json=body, timeout=5)
            )
        except httpx.HTTPError:
            raise CloudComputerError(NOT_ANSWERING) from None
        if asleep(response):
            raise CloudComputerError(_ASLEEP)
        return response

    def wake_soon(self, reason: str, *, session_id: str) -> None:
        """Start the early wake (`_early`) in the background for `session_id`'s chat and return
        at once; one at a time, and nothing without a broker. Whatever it meets is logged, never
        raised: a wrong guess fails no run."""
        if self._waker is None or self._waking_ahead():
            return
        self._ahead = asyncio.get_running_loop().create_task(self._early(reason, session_id))

    async def present(self, reason: str, *, session_id: str) -> PresenceAnswer:
        """The user is about to need the cloud computer for `session_id`'s chat: wake it early
        (`_early`, as `wake_soon` does) and answer what that did. An early wake under way is in
        flight; known awake asks nothing. Within a minute of the last answer the broker isn't
        asked again: a refusal is said again, else it is too soon. Never raises: a wake that
        breaks is refused."""
        if self._waking_ahead():
            stage = self._state if self._state in WAKING else None
            return PresenceAnswer("in_flight", _PRESENCE_ANSWERS[stage or "starting"].reason)
        if self._waker is None or self._known_awake():
            return PresenceAnswer("none", "awake")
        last = self._presence
        if last is not None and self._clock() - last[0] < _PRESENCE_LASTS:
            return self._since(last[1])
        answer = await self._early(reason, session_id)
        self._presence = (self._clock(), answer)
        return answer

    def _since(self, last: PresenceAnswer) -> PresenceAnswer:
        """What a report within a minute of `last` answers, asking nothing: the refusal again,
        or the one a start `last` followed ended in (the stage the broker last gave), else too
        soon, the computer awake or a start still under way."""
        if last.action == "refused":
            return last
        ended = _PRESENCE_ANSWERS[self._state] if self._state is not None else None
        if last.action != "none" and ended is not None and ended.action == "refused":
            return ended
        return PresenceAnswer("none", "too_soon")

    def _waking_ahead(self) -> bool:
        return self._ahead is not None and not self._ahead.done()

    def _known_awake(self) -> bool:
        return self._awake_at is not None and self._clock() - self._awake_at < 60

    async def _early(self, reason: str, session_id: str) -> PresenceAnswer:
        """The early wake: `ahead`, and a start it sets off told to `session_id` and every
        session told before, stage by stage until it ends, in the background (`_follow`). What
        the gate did, logged and never raised: a wake that breaks is refused."""
        under_way = self._state in WAKING
        try:
            waking = await self.ahead(reason)
        except Exception:
            # `ahead` checks the month's hours before admission, so an allowance refusal here is
            # rare; whatever it is, a guess never fails the run.
            logger.exception("early wake (%s) didn't start", reason)
            return PresenceAnswer("refused", "unavailable")
        logger.info("early wake (%s): %s", reason, waking.state)
        answer = _PRESENCE_ANSWERS[waking.state]
        if waking.state not in WAKING:
            return answer
        self._ahead = asyncio.get_running_loop().create_task(
            self._following(reason, session_id, waking)
        )
        return PresenceAnswer("in_flight", answer.reason) if under_way else answer

    async def _following(self, reason: str, session_id: str, waking: Waking) -> None:
        try:
            await self._follow(reason, session_id, waking)
        except Exception:
            logger.exception("early wake (%s) lost track of its start", reason)

    async def _follow(self, reason: str, session_id: str, waking: Waking) -> None:
        """Tell `session_id` each stage of the start the early wake set off (`waking`), read from
        the broker's status, never starting it again, until the start ends: ready, or why it
        can't wake. A status read that says sleeping has met the machine booted still holding
        the idle sleep it went to sleep with (the service keeps it on its disk): this wake set
        the start off, so it releases the hold with one more wake, as a step's wake would. A
        step's own wake meanwhile tells its own stages as before."""
        told: Waking | None = None
        released = False
        deadline = self._clock() + 600
        while True:
            if told is None or (waking.state, waking.reason) != (told.state, told.reason):
                self._tell(session_id, ComputerUpdate(waking.state, reason=waking.reason or None))
                told = waking
            if waking.state not in WAKING or self._clock() > deadline or self._waker is None:
                return
            await self._wait(2)
            status = await self._waker.status()
            if status.state == "sleeping" and not released:
                released = True
                status = await self._waker.wake(reason)
            waking = self._seen(status)

    async def follow(self, heard: Callable[[ComputerUpdate], None]) -> None:
        """Pass `heard` each stage the machine broker decides itself (`Waker.follow`: its idle
        sleep, a stop at the month's hours) once its stop went through, for ever, each ask naming
        the stamp last heard so one decided between asks is answered at once. Asleep, the
        computer is no longer known awake, so a step's wake asks the broker again (sleeping, then
        starting). A line that breaks (the broker restarting, or one too old to follow) is said
        once and dialled again after 1 s, doubling to a minute, quietly. Without a broker, it
        waits for ever."""
        if self._waker is None:
            await asyncio.Event().wait()
            return
        broken, seen = 0, ""
        while True:
            try:
                decided = await self._waker.follow(seen)
            except (OSError, ValueError) as error:
                broken += 1
                said = logger.warning if broken == 1 else logger.debug
                said("the machine broker's line broke, dialling again: %s", error)
                await self._wait(min(2.0 ** (broken - 1), 60.0))
                continue
            broken, seen, waking = 0, decided.stamp, decided.waking
            if waking.state != "ready":
                self._awake_at = None
            self._stage(waking.state)
            heard(ComputerUpdate(waking.state, reason=waking.reason or None))

    async def aclose(self) -> None:
        if self._ahead is not None:
            self._ahead.cancel()
            await asyncio.gather(self._ahead, return_exceptions=True)

    async def ahead(self, reason: str) -> Waking:
        """Start the wake for work a run will likely ask for (`reason`, why), never waiting for
        ready: a step's own wake still waits and tells the orb. The same gate as a step's wake,
        minus what a refusal does to the task: unknown usage or unset pricing start nothing
        (unavailable), nor do the month's hours used (out of hours), and admission may raise.
        Ready, asking nothing, without a broker or while the machine is known awake; else the
        broker's answer to the wake."""
        if self._waker is None or self._known_awake():
            return Waking("ready")
        if self.admission:
            meter = await self._waker.usage()
            if not isinstance(meter, ComputerUsage) or not meter.pricing_configured:
                return Waking("unavailable")
            if meter.out_of_hours:
                return Waking("out_of_hours")
            self.admission(meter)
        return self._seen(await self._waker.wake(reason))

    async def awake(self, session_id: str | None) -> None:
        if self._waker is None:
            return
        with phase("admission", session_id, self._clock):
            if self.admission:
                meter = await self._waker.usage()
                if meter is None or isinstance(meter, UsageUnavailable):
                    raise CloudComputerError((meter or UsageUnavailable("unavailable")).message)
                if not meter.pricing_configured:
                    raise CloudComputerError(
                        "Computer pricing is unavailable, so Atlas can't count what this "
                        "would cost. This action was not dispatched; do what you can without "
                        "the cloud computer."
                    )
                self.admission(meter)
        if self._known_awake():
            return
        with phase("readiness", session_id, self._clock):
            self._readying += 1
            try:
                await self._ready(session_id)
            finally:
                self._readying -= 1

    async def _ready(self, session_id: str | None) -> None:
        assert self._waker is not None
        waking = self._seen(await self._waker.wake())
        told = False
        previous_update: tuple[str, str] | None = None
        deadline = self._clock() + 600
        attempts = 0
        while waking.state in WAKING:
            attempts += 1
            if attempts > 300 or self._clock() > deadline:
                reason = "Your computer could not finish waking. Try again in a few minutes."
                if session_id is not None:
                    self._tell(session_id, ComputerUpdate("unavailable", reason=reason))
                raise CloudComputerError(reason)
            update = (waking.state, waking.reason)
            if session_id is not None and update != previous_update:
                self._tell(session_id, ComputerUpdate(waking.state, reason=waking.reason))
                told = True
                previous_update = update
            if waking.recovery_id:
                await self._reconcile(waking.recovery_id)
            await self._wait(2)
            waking = self._seen(await self._waker.wake())
        if waking.state != "ready":
            if session_id is not None:
                self._tell(session_id, ComputerUpdate(waking.state, reason=waking.reason))
            raise CloudComputerError(waking.reason or NOT_ANSWERING)
        self._awake_at = self._clock()
        if told and session_id is not None:
            self._tell(session_id, ComputerUpdate("ready", reason=waking.reason or None))

    def _seen(self, waking: Waking) -> Waking:
        """`waking`, a start counted when it is the first answer of one."""
        if waking.state in WAKING and self._state not in WAKING:
            self.starts += 1
        self._stage(waking.state)
        return waking

    def _stage(self, state: ComputerLifecycle) -> None:
        """The machine broker said `state`; ready, whoever asked, tells every `when_woken`."""
        self._state = state
        if state == "ready":
            for woken in self._woken:
                woken()

    async def _reconcile(self, identity: str) -> None:
        if self.authority is None:
            raise CloudComputerError(
                "The computer is held until Atlas can check its current tasks, so it "
                "can't be used right now."
            )
        response = await self._http.get("/machine/recovery")
        response.raise_for_status()
        state: dict[str, Any] = response.json()
        if state.get("operation_id") == identity and state.get("phase") == "awake":
            self._recovered()
            return
        if state.get("operation_id") != identity or state.get("phase") != "reconciling":
            raise CloudComputerError("The computer's recovery changed. Try again.")
        raw: object = state.get("task_ids")
        tasks = cast(list[Any], raw)
        if not isinstance(raw, list) or any(not isinstance(task, str) for task in tasks):
            raise CloudComputerError("The computer could not verify its retained tasks.")
        response = await self._http.post(
            "/machine/reconcile",
            json={
                "operation_id": identity,
                "tasks": self.authority(tasks),
            },
        )
        if not response.is_success:
            raise CloudComputerError(
                "The computer is held because recovery could not finish, so it can't "
                "be used right now."
            )
        self._recovered()
