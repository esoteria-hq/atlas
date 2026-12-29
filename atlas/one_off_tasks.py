"""The engine's one-off background tasks, every kind under one owner: work started beside a request
or a loop's pass that nobody awaits. Forget everything stops each kind that reads the user's data
(`hold`) but those that go on (`GOES_ON_THROUGH_FORGET`); the engine's stop cancels them all
(`aclose`). `scripts/check_background_tasks.py` fails a task started any other way
(docs/adr/2026-11-09-engine-services-declare-what-they-need.md)."""

import asyncio
import logging
from collections.abc import AsyncGenerator, Callable, Coroutine
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Literal

logger = logging.getLogger(__name__)

type OneOffKind = Literal[
    # A chat's title, from its first words (`harness.titles`).
    "title",
    # A chat's live status line, written by the side model (`harness.status_lines`).
    "status_line",
    # An app set up to tell Atlas of its changes once the user connects it, or Slack's
    # conversations listed again (`connections.instant_sources`).
    "app_setup",
    # A meeting recording's transcript (`api.recordings`).
    "transcript",
    # The overview of a Rolodex page opened before it landed, by the side model
    # (`api.rolodex_overviews`).
    "overview",
    # The finished meetings' write-ups read into parts (`api.write_up_parts`).
    "write_up_reading",
    # The Mac asked whether a document the Rolodex read has changed (`api.rolodex_reading`).
    "documents_changed",
    # A Rolodex reading's held copy applied onto the Rolodex once its check ended
    # (`api.rolodex_checks`).
    "rolodex_apply",
    # An office file's pages drawn for the app to show (`api.office_pages`).
    "page_drawing",
    # A card's action carried out, or a held page let go, once the user decided
    # (`api.approval_cards`).
    "card_action",
    # The user's answer on a card, taken once the run that refused it ends (`api.connect_cards`).
    "reply_after_run",
    # A Sign-in answer's value let go once the run it started ends (`api.sign_in_answers`).
    "answer_after_run",
    # The day's starters a new chat offers, written by the side model (`api.day_starters`).
    "starters",
    # A sign-in by code, asked about at the vendor until the user enters it (`api.sign_ins`).
    "device_sign_in",
    # The calendar's coming days listed for Routines, going on after a read stops waiting
    # (`api.calendar_ahead`).
    "calendar_ahead",
    # Foreground screen-control lease suspend, resume, or end notifications to the device
    # (`api.screen_lease_hooks`).
    "screen_lease",
    # Pre-warming and non-blocking teardown of subscription side-call workers
    # (`harness.side_workers`).
    "side_worker",
    # Non-blocking teardown of parked warm subscription chat sessions
    # (`harness.warm_chat_sessions`).
    "warm_chat",
    # Fast continual-harness refinement triggered by user draft revisions
    # (`api.self_improvement_hooks`).
    "fast_refiner",
    # Bounded post-turn memory extraction respecting forget markers (`harness.turn_memory`).
    "turn_memory",
    # Background warm-up of the bundled skill catalog at startup (`api.own_work`).
    "skill_catalog",
    # The local MCP servers a chat's turn used, closed as it ends (`integrations.mcp_stdio`).
    "local_mcp",
]

# The kinds Forget everything leaves going: each carries on what the user decided or asked for, or
# writes only what Forget everything keeps.
GOES_ON_THROUGH_FORGET: frozenset[OneOffKind] = frozenset(
    {
        "card_action",
        "reply_after_run",
        "answer_after_run",
        "page_drawing",
        "device_sign_in",
        "skill_catalog",
        "local_mcp",
    }
)


class ForgetEverythingRuns(RuntimeError):
    """A one-off task began writing the user's data while Forget everything runs (`writing`)."""


@dataclass(frozen=True)
class _OneOff:
    kind: OneOffKind
    # Called once Forget everything has finished, when it cut this one off.
    again: Callable[[], object] | None


class OneOffTasks:
    """Every one-off background task of one engine, by kind."""

    def __init__(self) -> None:
        self._going: dict[asyncio.Task[Any], _OneOff] = {}
        self._held = False
        self._closed = False
        self._cut_off: list[Callable[[], object]] = []
        self._writing: dict[asyncio.Future[None], asyncio.Task[Any] | None] = {}

    def start(
        self,
        kind: OneOffKind,
        work: Coroutine[Any, Any, object],
        *,
        again: Callable[[], object] | None = None,
    ) -> None:
        """Spawn `work` without returning its Task (for `Concern.start`, which awaits tasks)."""
        self.spawn(kind, work, again=again)

    def spawn[T](
        self,
        kind: OneOffKind,
        work: Coroutine[Any, Any, T],
        *,
        again: Callable[[], object] | None = None,
    ) -> asyncio.Task[T]:
        """Run `work` beside whatever is running, on the running event loop. Forget everything
        stops it unless its kind goes on (`GOES_ON_THROUGH_FORGET`), and calls `again` once it has
        finished, so work that must happen reads what is left; the engine's stop cancels it. Started
        while either holds it back, it is cancelled before it begins. A task that raises is only
        logged by asyncio: `work` handles its own failures, unless its starter awaits the task."""
        task = asyncio.get_running_loop().create_task(_run(work), name=f"one-off {kind}")
        # A task cancelled before it began never ran `work`; closing it says so to Python.
        task.add_done_callback(lambda _: work.close())
        one_off = _OneOff(kind, again)
        if self._closed or (self._held and kind not in GOES_ON_THROUGH_FORGET):
            task.cancel()
            if not self._closed and again is not None:
                self._cut_off.append(again)
            return task
        self._going[task] = one_off
        task.add_done_callback(self._ended)
        return task

    @asynccontextmanager
    async def writing(self) -> AsyncGenerator[None]:
        """The running task writes the user's data meanwhile. Forget everything, beginning, waits
        for this block to end before it deletes anything; begun while Forget everything runs, it
        raises `ForgetEverythingRuns` and writes nothing."""
        if self._held:
            raise ForgetEverythingRuns("Forget everything is running, so Atlas changed nothing.")
        ended = asyncio.get_running_loop().create_future()
        self._writing[ended] = asyncio.current_task()
        try:
            yield
        finally:
            del self._writing[ended]
            ended.set_result(None)

    async def forget_finished(self) -> None:
        """Returns once Forget everything has finished, or was refused (`go_on`); at once when it
        isn't running."""
        if not self._held:
            return
        finished = asyncio.get_running_loop().create_future()
        self._cut_off.append(lambda: finished.done() or finished.set_result(None))
        await finished

    def hold(self) -> list[asyncio.Future[Any]]:
        """Forget everything begins: each task going that it stops is cancelled, and returned for
        it to wait out, with each write of the user's data going (`writing`), done once that write
        ends, never waiting for the rest of its task; until `go_on`, one of the kinds it stops
        started is cancelled at once, and none begins writing."""
        self._held = True
        stopped: list[asyncio.Future[Any]] = []
        waited = list(self._writing)
        for task, one_off in self._going.items():
            if task.done() or one_off.kind in GOES_ON_THROUGH_FORGET:
                continue
            task.cancel()
            stopped.append(task)
            if one_off.again is not None:
                self._cut_off.append(one_off.again)
        if stopped:
            logger.info("Forget everything stops one-off tasks: %s", ", ".join(self.kinds(stopped)))
        if waited:
            logger.info(
                "Forget everything waits for one-off tasks: %s", ", ".join(self.kinds(waited))
            )
        return stopped + waited

    def kinds(self, waited: list[asyncio.Future[Any]]) -> list[OneOffKind]:
        """The kinds of the tasks this owner started among `waited` (`hold`'s writes by their
        task)."""
        tasks = {self._writing.get(each, each) for each in waited}
        return sorted({one_off.kind for task, one_off in self._going.items() if task in tasks})

    def go_on(self) -> None:
        """Forget everything has finished: what it cut off that must happen starts again."""
        self._held = False
        cut_off, self._cut_off = self._cut_off, []
        for again in cut_off:
            try:
                again()
            except Exception:
                logger.exception("starting again work Forget everything cut off failed")

    async def aclose(self) -> None:
        """The engine stops: every task going is cancelled and waited out; none starts after."""
        self._closed = True
        going = list(self._going)
        for task in going:
            task.cancel()
        await asyncio.gather(*going, return_exceptions=True)

    def _ended(self, task: asyncio.Task[Any]) -> None:
        self._going.pop(task, None)


async def _run[T](work: Coroutine[Any, Any, T]) -> T:
    # Every one-off task runs this, so a look at the engine's tasks finds each one by its owner.
    return await work
