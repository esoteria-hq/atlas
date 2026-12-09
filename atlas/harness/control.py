"""RunControl: reaching into a run from outside it
(docs/adr/2026-11-04-a-message-sent-while-atlas-works-waits-for-the-step.md;
docs/adr/2026-11-07-a-message-sent-to-a-stuck-model-call-cuts-it-short.md)."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass
from typing import Literal

from atlas.harness.model_call_limits import Silence
from atlas.pictures import Picture

type CorrectionStatus = Literal["redirected", "steered"]

STUCK_SECONDS = 30.0

STOPPED_FIRST = "You stopped Atlas before it read this message."
ENDED_FIRST = "Atlas's reply ended before it read this message. Send it again."
RESTARTING_FIRST = "Atlas is restarting and didn't read this message. Send it again in a minute."
HANDED_OVER_FIRST = "Atlas handed the screen to the user before it read this message."


class CallCancelled(Exception):
    """The model call in flight was cut short by `RunControl.cancel_model_call`."""


class CorrectionRefused(Exception):
    """The run will never take this correction: it was stopped, or it ended first."""


class HandedOver(CorrectionRefused):
    """The run ended waiting on the user's Hand back before it took this correction
    (`RunControl.hand_over`)."""


@dataclass(eq=False)
class Correction:
    """A message the user sent while the run works, waiting for the run to take it."""

    text: str
    status: CorrectionStatus
    # Raises CorrectionRefused when the run never takes it.
    taken: asyncio.Future[int]
    told: str | None = None
    # Called synchronously inside message persistence; never called for a stopped correction.
    prepare: Callable[[], str | None] | None = None
    pictures: tuple[Picture, ...] = ()
    on_recorded: Callable[[int], None] | None = None
    redirect: bool = False


class RunControl:
    """How someone outside a run reaches into it while it works. One per run. Only a model call is
    ever cancelled: its request is aborted at once. A tool that has started always finishes and its
    result is saved, because it may already have acted (save, then act); tools run on the event
    loop, so a stop is seen after the running tool returns."""

    def __init__(self) -> None:
        self._stop_requested = False
        self._restart_requested = False
        self._in_call = False
        self._cancel_requested = False
        self._waiting: asyncio.Task[object] | None = None
        self._corrections: list[Correction] = []
        self._ended = False
        self._handed_over = False
        self.stopped = asyncio.Event()
        self._cut_when_stuck = False
        self._last_event = 0.0
        self._thinking_quietly = False
        self._stuck_check: asyncio.TimerHandle | None = None

    @property
    def stop_requested(self) -> bool:
        return self._stop_requested

    def stop(self) -> None:
        """Ask the run to stop: the model call in flight is cut short, no tool starts after
        this, corrections it hasn't taken are refused, and the run ends with status
        "interrupted"."""
        self._stop_requested = True
        self.stopped.set()
        self._refuse_corrections(STOPPED_FIRST)
        self.cancel_model_call()

    @property
    def restart_requested(self) -> bool:
        return self._restart_requested

    def yield_for_restart(self) -> None:
        """Ask the run to give its task back because the engine is stopping: the step going now,
        a model call or a tool, finishes; no step starts after it, the calls its last model call
        made that haven't started are answered as not run, and the run ends with status
        "yielded", its task ready for the next engine to pick up where it stopped."""
        self._restart_requested = True

    def end(self) -> None:
        """The run is over: corrections it hasn't taken are refused, and so is any later one."""
        self._ended = True
        self._refuse_corrections(ENDED_FIRST)

    def hand_over(self) -> None:
        """The run ends here waiting on the user's Hand back: corrections it hasn't taken are
        refused (`HandedOver`) instead of carrying it on, and so is any later one."""
        self._handed_over = True
        self._refuse_corrections(HANDED_OVER_FIRST, HandedOver)

    def correct(
        self,
        text: str,
        told: str | None = None,
        *,
        prepare: Callable[[], str | None] | None = None,
        pictures: tuple[Picture, ...] = (),
        on_recorded: Callable[[int], None] | None = None,
        redirect: bool = False,
    ) -> Correction:
        """Hand the run a message the user sent while it works; the model reads `told` in its place
        when given. Raises CorrectionRefused once the run has been asked to stop, to yield for a
        restart, or has ended, and HandedOver once it handed over. When `redirect` is true and a
        cancellable model call is in flight, it is cut short at once so the run reads the message
        without waiting for that call to finish; otherwise it waits for the step going (cutting a
        silent stuck call after STUCK_SECONDS)."""
        if self._handed_over:
            raise HandedOver(HANDED_OVER_FIRST)
        if self._stop_requested or self._ended:
            raise CorrectionRefused(STOPPED_FIRST if self._stop_requested else ENDED_FIRST)
        if self._restart_requested:
            raise CorrectionRefused(RESTARTING_FIRST)
        correction = Correction(
            text,
            "steered",
            asyncio.get_running_loop().create_future(),
            told,
            prepare,
            pictures,
            on_recorded,
            redirect=redirect,
        )
        self._corrections.append(correction)
        if redirect and self._in_call and self._cut_when_stuck:
            if self.cancel_model_call() or self._cancel_requested:
                for waiting in self._corrections:
                    waiting.status = "redirected"
        else:
            self._watch_for_stuck()
        return correction

    def heard(self, silence: Silence) -> None:
        """The model call going heard from the model, and is now in `silence` (thinking quietly
        or not): told by the model API's stream (`OpenAITransport.stream`'s `heard`)."""
        # real clock: when the model was last heard, for a silent call's limit
        self._last_event = asyncio.get_running_loop().time()
        self._thinking_quietly = silence == "thinking"
        self._watch_for_stuck()

    @property
    def has_corrections(self) -> bool:
        """Corrections are waiting for the run to take them."""
        return bool(self._corrections)

    @property
    def has_redirect(self) -> bool:
        """A chat correction asking to redirect the run is waiting."""
        return any(correction.redirect for correction in self._corrections)

    def take_corrections(self) -> list[Correction]:
        """The corrections waiting, oldest first; the run stores each and resolves `taken`."""
        corrections, self._corrections = self._corrections, []
        return corrections

    def cancel_model_call(self) -> bool:
        """Cut the model call in flight short, aborting its request; the run's loop then sees
        CallCancelled and decides whether the run goes on. False when no call is in flight."""
        if not self._in_call or self._cancel_requested:
            return False
        self._cancel_requested = True
        if self._waiting is not None:
            self._waiting.cancel()
        return True

    async def model_call[Part](
        self, parts: AsyncGenerator[Part], *, cut_when_stuck: bool = False
    ) -> AsyncGenerator[Part]:
        """The model call's parts as they stream, until `cancel_model_call` cuts it short: the
        stream is then closed, which aborts the request, and CallCancelled is raised. A run asked to
        stop raises it before the call starts, so no model call follows a stop. Iterate it from the
        task that runs the run: that task is what a cancel interrupts."""
        task = asyncio.current_task()
        assert task is not None, "a model call runs in a task"
        self._in_call = True
        self._cancel_requested = self._stop_requested
        self._cut_when_stuck = cut_when_stuck
        # real clock: when the model was last heard, for a silent call's limit
        self._last_event = asyncio.get_running_loop().time()
        self._thinking_quietly = False
        self._watch_for_stuck()
        try:
            while not self._cancel_requested:
                self._waiting = task
                try:
                    part = await anext(parts)
                except StopAsyncIteration:
                    return
                except asyncio.CancelledError:
                    if not self._cancel_requested or task.uncancel() > 0:
                        raise
                    break
                finally:
                    self._waiting = None
                yield part
            await parts.aclose()
            raise CallCancelled
        finally:
            self._in_call = False
            self._cut_when_stuck = False
            self._unwatch()
            await parts.aclose()

    def _watch_for_stuck(self) -> None:
        self._unwatch()
        if not (
            self._in_call
            and self._cut_when_stuck
            and self._corrections
            and not self._cancel_requested
            and not self._thinking_quietly
        ):
            return
        loop = asyncio.get_running_loop()
        # real clock: a silent model call's time limit
        due = max(self._last_event + STUCK_SECONDS - loop.time(), 0.0)
        # real clock: a silent model call's time limit
        self._stuck_check = loop.call_later(due, self._cut_if_stuck)

    def _cut_if_stuck(self) -> None:
        self._stuck_check = None
        loop = asyncio.get_running_loop()
        # real clock: a silent model call's time limit
        if loop.time() - self._last_event < STUCK_SECONDS:
            self._watch_for_stuck()
            return
        waiting = list(self._corrections)
        if waiting and self.cancel_model_call():
            for correction in waiting:
                correction.status = "redirected"

    def _unwatch(self) -> None:
        if self._stuck_check is not None:
            self._stuck_check.cancel()
            self._stuck_check = None

    def _refuse_corrections(
        self, why: str, refusal: type[CorrectionRefused] = CorrectionRefused
    ) -> None:
        for correction in self.take_corrections():
            if not correction.taken.done():
                correction.taken.set_exception(refusal(why))
