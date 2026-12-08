"""Bounded, task-owned Chrome processes with request-local selection and durable profiles."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from contextvars import ContextVar
from pathlib import Path

from cloud_computer.async_cleanup import finish_cleanup
from cloud_computer.browser import Browser, BrowserRefusal, NotAllowed
from cloud_computer.browser_checkpoint import checkpoint, page_note
from cloud_computer.browser_proxy import BrowserProxy
from cloud_computer.browser_screen import TabForm
from cloud_computer.browsing_place import CloudExit, Place, where
from cloud_computer.challenges import ChallengeLog, add_counts
from cloud_computer.chrome import (
    ChromeError,
    close_left_over,
    drop_caches,
    find_chrome,
    reduced_user_agent,
)
from cloud_computer.contracts import BrowsingRoute, ChallengeCounts
from cloud_computer.contracts_base import task_digest
from cloud_computer.display import Display
from cloud_computer.dock import DockApp
from cloud_computer.idle_closing import IdleClosing
from cloud_computer.leases import Leases
from cloud_computer.owned_browser import Gap, OwnedBrowser, between_steps
from cloud_computer.password_managers import ManagerStates
from cloud_computer.rep_clock import RepClock
from cloud_computer.screen import Control
from cloud_computer.sign_ins import SignIns
from cloud_computer.sign_ins_migration import start_carrying_over
from cloud_computer.this_computer import ChromeCantStart, ThisComputer, chrome_cant_start
from cloud_computer.turns import Turns
from cloud_computer.web_bot_auth import Signer

_LOG = logging.getLogger(__name__)

_KEPT_FORMS = 16
# A task refused a display stays in the queue this long after it last asked.
_QUEUED_FOR = 30.0


class DisplayBusy(BrowserRefusal):
    status = 423


class DisplayAsleep(BrowserRefusal):
    status = 503


class Browsers:
    def __init__(
        self,
        data: Path,
        *,
        proxy: BrowserProxy | None = None,
        headless: bool,
        chrome: Path | None,
        give_up_after: float,
        wait_for_turn: float,
        holder_quiet_after: float,
        parked_for: float,
        limit: int = 4,
        screen_socket: Path | None = None,
        desktop: Path | None = None,
        rep_clock: RepClock | None = None,
        freeze_after: float = 30.0,
        save_sign_ins_every: float = 2.0,
        idle_closing: IdleClosing | None = None,
        clock: Callable[[], float] | None = None,
        signer: Signer | None = None,
        cloud_exit: CloudExit | None = None,
        this_computer: ThisComputer | None = None,
    ) -> None:
        """On the user's own computer (`this_computer`), every Chrome calls itself plain Chrome
        and runs headless, except in a window the user asked to see (`show`, `hide`)."""
        self._data, self._chrome = data, chrome
        self._headless = headless or this_computer is not None
        self._this_computer = this_computer
        self._user_agent = reduced_user_agent(find_chrome(chrome)) if this_computer else None
        self._signer = signer
        self.sign_ins = SignIns(data)
        self.manager_states = ManagerStates(data)
        self._save_every = save_sign_ins_every
        self.proxy = proxy
        self._freeze_after = freeze_after
        self.may_freeze: Callable[[], bool] = lambda: True
        self._idle_closing = idle_closing or IdleClosing()
        self._clock = clock or (lambda: asyncio.get_running_loop().time())
        self.in_use: Callable[[str], Awaitable[bool]] = _never
        self.watched: Callable[[str | None], bool] = lambda _: False
        self._invalidate_new = (data / "machine-recovery.json").is_file()
        self._rep_clock = rep_clock or RepClock()
        self.cloud_exit = cloud_exit
        self.leases = Leases(data / "task-leases")
        self.leases.lift_hour_ceiling()
        self._give_up_after, self._wait = give_up_after, wait_for_turn
        self._quiet, self._parked, self._limit = holder_quiet_after, parked_for, limit
        self._legacy_screen = screen_socket
        self._desktop = desktop
        self.launcher: Callable[[str, DockApp], Awaitable[None]] | None = None
        self.hand_back_on_close: Callable[[str | None, Browser], Awaitable[None]] | None = None
        self._handing_back: set[asyncio.Task[None]] = set()
        self._controls: dict[str | None, Control] = {}
        self._downloads: dict[str | None, tuple[Path, str]] = {}
        self._owned: dict[str | None, OwnedBrowser] = {}
        self._kept_forms: dict[str | None, TabForm] = {}
        self._lock = asyncio.Lock()
        self._waiting: dict[str | None, tuple[float, float]] = {}
        self._selection: ContextVar[OwnedBrowser] = ContextVar("owned_browser")

    @property
    def current(self) -> OwnedBrowser:
        return self._selection.get()

    @property
    def held(self) -> bool:
        return any(entry.turns.held() for entry in self._owned.values())

    def held_fill_values(self) -> set[str]:
        """Every value a private fill typed that a page of any browser may still hold."""
        return {
            value
            for entry in self._owned.values()
            if (held := entry.browser.held_fills) is not None
            for value in held.values()
        }

    @asynccontextmanager
    async def select(
        self,
        task_id: str | None,
        *,
        create: bool = True,
        restore_browser: bool = True,
        downloads: tuple[Path, str] | None = None,
        session_id: str | None = None,
    ) -> AsyncGenerator[OwnedBrowser]:
        """The task's browser, started when `create`; given `downloads` (a folder and Atlas's name
        for it), a browser started for the task from then on saves its downloads there."""
        if downloads is not None:
            self._downloads[task_id] = downloads
        if create:
            await self._settle_exit(task_id)
            await self._settle_sign_ins(task_id)
        async with self._lock:
            if task_id and self.leases.deleted(task_id):
                raise BrowserRefusal("This task was deleted; its display cannot be recreated.")
            entry = self._owned.get(task_id)
            if (
                entry is not None
                and create
                and restore_browser
                and not entry.requests
                and entry.control.holder == "atlas"
                and (not entry.browser.running or await self._on_another_clock(entry, session_id))
            ):
                entry = await self._restart(task_id, entry)
            if entry is None:
                if not create:
                    raise BrowserRefusal(
                        "This task has no live display. Atlas restores it when work needs it."
                    )
                now = asyncio.get_running_loop().time()
                self._waiting = {
                    key: times
                    for key, times in self._waiting.items()
                    if now - times[1] < _QUEUED_FOR
                }
                first = self._waiting.get(task_id, (now, now))[0]
                self._waiting[task_id] = (first, now)
                if min(self._waiting, key=lambda key: self._waiting[key][0]) != task_id:
                    raise DisplayBusy("Another task is first in the display queue.")
                await self._room()
                try:
                    entry = await self._new(task_id)
                except BaseException:
                    self._waiting.pop(task_id, None)
                    raise
                self._owned[task_id] = entry
                self._waiting.pop(task_id, None)
            entry.requests += 1
            entry.used = self._clock()
            if create and entry.turns.starts_run(session_id):
                entry.form_waits_until = 0.0
                entry.shown_with_no_run = False
        if create:
            try:
                await entry.wait_unfrozen()
            except BaseException:
                entry.requests -= 1
                raise
        token = self._selection.set(entry)
        try:
            yield entry
        finally:
            self._selection.reset(token)
            entry.requests -= 1

    async def _settle_exit(self, task_id: str | None) -> None:
        entry = self._owned.get(task_id)
        if self.cloud_exit and self._route() == "cloud" and not (entry and entry.browser.running):
            await self.cloud_exit.place()

    async def _settle_sign_ins(self, task_id: str | None) -> None:
        entry = self._owned.get(task_id)
        if not (entry and entry.browser.running):
            await self.sign_ins.landed()

    async def _on_another_clock(self, entry: OwnedBrowser, session_id: str | None) -> bool:
        return (
            entry.browser.place != self._place()
            and entry.turns.starts_run(session_id)
            and not entry.turns.held()
            and not entry.browser.has_parked()
            and not self.downloading(entry.task_id)
            and not (entry.task_id is not None and await self.in_use(entry.task_id))
        )

    async def _restart(self, task_id: str | None, entry: OwnedBrowser) -> OwnedBrowser:
        async with entry.control.automation(), entry.mutex:
            held = self.held_fill_values()
            await finish_cleanup(entry.browser.close())
            if entry.control.holder != "atlas":
                raise NotAllowed("The user took over; hand back before restoring the browser.")
            entry.control.invalidate()
            entry.browser = self._browser(task_id, entry.display, self._place())
            entry.frozen = entry.shown = entry.closed_by_the_user = False
            try:
                await self._start(entry.browser)
                entry.browser.invalidate()
            except BaseException:
                await finish_cleanup(entry.browser.close())
                raise
            if (kept := self._kept_forms.pop(task_id, None)) is not None:
                cleaned = kept.without(held)
                if cleaned.fields:
                    await entry.browser.screen.fill(cleaned)
            return entry

    def between_steps(
        self, task_id: str | None, *, wait: bool = True
    ) -> AbstractAsyncContextManager[Gap]:
        return between_steps(self._owned, self._lock, task_id, wait=wait)

    def keeps_what_atlas_typed(self, task_id: str | None) -> bool:
        entry = self._owned.get(task_id)
        return entry is not None and entry.keeps_what_atlas_typed(self._clock())

    async def show(self, task_id: str | None) -> None:
        """On the user's own computer, for the user to watch or once they took the task over: its
        Chrome starts again in a window, on the same profile, the page in front and its form, once
        Atlas's step under way ends. One already shown stays as it is."""
        if self._this_computer is None:
            return
        async with self.between_steps(task_id) as gap:
            entry = gap.entry
            if task_id and self.leases.deleted(task_id):
                raise BrowserRefusal("This task was deleted; its display cannot be recreated.")
            if entry is None:
                await self._room()
                entry = self._owned[task_id] = await self._new(task_id, shown=True)
                entry.shown_with_no_run = True
                return
            if entry.shown and entry.browser.running and not entry.closed_by_the_user:
                return
            await self._reopen(entry, task_id, shown=True)
            entry.used, entry.shown_with_no_run = self._clock(), not entry.turns.run_going()
            self._hand_back_when_closed(entry.browser, task_id)

    async def hold(self, task_id: str | None) -> None:
        """On the user's own computer, once the user took the task over: its Chrome runs, started
        headless on its last page and form if it had closed or died, and thawed, so the Screen
        shows it and takes the user's input. A running Chrome is left as it is, so a form keeps
        what Atlas typed, and so is a window Show opened."""
        if self._this_computer is None:
            return
        async with self.between_steps(task_id) as gap:
            entry = gap.entry
            if task_id and self.leases.deleted(task_id):
                raise BrowserRefusal("This task was deleted; its display cannot be recreated.")
            if entry is None:
                await self._room()
                self._owned[task_id] = await self._new(task_id)
                return
            entry.used = self._clock()
            if entry.browser.running and not entry.closed_by_the_user:
                await entry.wait_unfrozen()
                return
            await self._reopen(entry, task_id, shown=False)

    def _hand_back_when_closed(self, browser: Browser, task_id: str | None) -> None:
        handing_back = self.hand_back_on_close
        if handing_back is None:
            return

        async def hand_back() -> None:
            try:
                await handing_back(task_id, browser)
            except Exception:  # noqa: BLE001 - Atlas holds the task again all the same
                _LOG.warning("Handing %s back as its window closed failed", task_id, exc_info=True)

        def closed() -> None:
            if (entry := self._owned.get(task_id)) is not None and entry.browser is browser:
                entry.closed_by_the_user = True
            task = asyncio.get_running_loop().create_task(hand_back())
            self._handing_back.add(task)
            task.add_done_callback(self._handing_back.discard)

        browser.when_window_closed(closed)

    def chrome_of(self, task_id: str | None) -> Browser | None:
        """The task's Chrome while it runs, for a viewer: never starts, thaws or keeps one."""
        entry = self._owned.get(task_id)
        return entry.browser if entry is not None and entry.browser.running else None

    def shown(self, task_id: str | None) -> bool:
        entry = self._owned.get(task_id)
        return entry is not None and entry.shown

    async def open_for_a_viewer(self, task_id: str | None) -> None:
        """Someone opened the task's page while its Chrome is closed: it starts headless on its
        last page and form, as for a request, but nothing holds it, so it closes as an idle one
        does. Not for a deleted task, one with no page yet, with no room for another Chrome, while
        another task waits in the display queue, or while memory runs low."""
        if task_id is None or not page_note(self.root(task_id)).is_file():
            return
        await self._settle_sign_ins(task_id)
        async with self._lock:
            now = asyncio.get_running_loop().time()
            if (
                task_id in self._owned
                or self.leases.deleted(task_id)
                or len(self._owned) >= self._limit
                or any(
                    key != task_id and now - times[1] < _QUEUED_FOR
                    for key, times in self._waiting.items()
                )
                or self._idle_closing.memory_low()
            ):
                return
            self._owned[task_id] = await self._new(task_id)

    async def viewer_arrived(self, task_id: str | None) -> None:
        """Someone began watching the task's Chrome: its pages thaw for a first picture, and freeze
        again `freeze_after` later if nothing else uses them."""
        if entry := self._owned.get(task_id):
            entry.used = self._clock()
            with contextlib.suppress(Exception):
                await entry.wait_unfrozen()

    async def hide(self, task_id: str | None) -> None:
        """On the user's own computer, as the user hands the task back or closes the window they
        watched: its window closes. Handed back with it still open, or closed while the pane shows
        it, its Chrome starts again headless on the same page and form, so the Screen stays live;
        otherwise one the user closed, one that quit or won't start is left for the next request."""
        async with self.between_steps(task_id) as gap:
            if gap.entry is not None and gap.entry.shown:
                await self._hide(gap.entry)

    async def _hide(self, entry: OwnedBrowser) -> None:
        entry.used = self._clock()
        pane_keeps_it = self.watched(entry.task_id) and entry.control.holder == "atlas"
        try:
            if (entry.closed_by_the_user or not entry.browser.running) and not pane_keeps_it:
                await self._close_on_its_page(entry, entry.task_id)
            else:
                await self._reopen(entry, entry.task_id, shown=False)
        except Exception:  # noqa: BLE001 - the window is gone all the same; the next request retries
            _LOG.warning("Atlas's Chrome didn't start again hidden", exc_info=True)
        finally:
            entry.shown = entry.shown_with_no_run = False

    async def _close_on_its_page(self, entry: OwnedBrowser, task_id: str | None) -> None:
        in_front = entry.browser.live_url
        if not in_front.startswith(("http://", "https://")):
            in_front = entry.browser.page_url
        await finish_cleanup(entry.browser.close())
        if in_front.startswith(("http://", "https://")):
            checkpoint(page_note(self.root(task_id)), in_front)

    async def _reopen(self, entry: OwnedBrowser, task_id: str | None, *, shown: bool) -> None:
        """Within `between_steps`, which holds the entry's mutex."""
        live = await self._form_to_carry(entry)
        kept = self._kept_forms.pop(task_id, None)
        if live is not None:
            form: TabForm | None = live
        elif kept is not None:
            cleaned = kept.without(self.held_fill_values())
            form = cleaned if cleaned.fields else None
        else:
            form = None
        await self._close_on_its_page(entry, task_id)
        entry.browser = self._browser(task_id, entry.display, self._place(), shown=shown)
        entry.shown, entry.frozen, entry.closed_by_the_user = shown, False, False
        try:
            await self._start(entry.browser)
            entry.browser.invalidate()
        except BaseException:
            await finish_cleanup(entry.browser.close())
            entry.shown = False
            raise
        if form is not None:
            await entry.browser.screen.fill(form)
            if shown and form.fields:
                self._keep_form(task_id, form)

    async def _form_to_carry(self, entry: OwnedBrowser) -> TabForm | None:
        await entry.thawed_for_closing()
        form = await entry.browser.screen.form() if entry.browser.running else None
        return form.without(self.held_fill_values()) if form is not None else None

    async def freeze_idle(self) -> None:
        """Freeze the pages of each task browser nothing has used for `freeze_after` seconds: no
        request, no turn held, not in the user's hands."""
        if not self.may_freeze():
            return
        now = self._clock()
        for entry in list(self._owned.values()):
            if entry.frozen or entry.freeze_lock.locked() or not self._idle(entry, now):
                continue
            async with entry.freeze_lock:
                if not entry.frozen and self._idle(entry, now) and self.may_freeze():
                    await entry.browser.set_pages_state("frozen")
                    entry.frozen = True

    async def keep_freezing(self) -> None:
        """`freeze_idle` every few seconds, for the service's life."""
        while True:
            await asyncio.sleep(min(10.0, self._freeze_after / 2))
            with contextlib.suppress(Exception):
                await self.freeze_idle()

    async def close_idle(self) -> None:
        """Close each task browser idle past `IdleClosing`'s time, or whose run let go of it when
        `when_its_run_ends` and the pane alone doesn't `watched` it (a window shown goes even while
        watched, its Chrome starting again hidden for the pane; one shown once its run had ended
        waits for a later run's end or the idle time), oldest-idle first and at most `at_most` a
        check; its next request reopens it on its last page, with the form its tab in front held."""
        rule = self._idle_closing
        low = rule.memory_low()
        after = rule.after_when_low if low else rule.after
        now = self._clock()

        def used_before(entry: OwnedBrowser) -> float:
            ended = not entry.turns.run_going() and not entry.shown_with_no_run
            run_ended = rule.when_its_run_ends and ended
            pane_only = self.watched(entry.task_id) and not entry.shown
            return now if run_ended and not pane_only else now - after

        oldest_first = sorted(
            (e for e in self._owned.values() if e.task_id and e.used <= used_before(e)),
            key=lambda entry: entry.used,
        )
        closed = 0
        for entry in oldest_first:
            if closed >= rule.at_most:
                return
            async with self._lock:
                if self._owned.get(entry.task_id) is not entry or not await self._closable(
                    entry, used_before(entry)
                ):
                    continue
                if entry.shown and self.watched(entry.task_id):
                    async with entry.mutex:
                        await self._hide(entry)
                    continue
                await self._close_idle(entry)
            closed += 1
            _LOG.info(
                "Closed %s's idle browser: unused for %d minutes%s",
                entry.task_id,
                (now - entry.used) // 60,
                " while memory runs low" if low else "",
            )

    async def keep_closing_idle(self) -> None:
        """`close_idle` once a check comes round, for the service's life."""
        while True:
            await self._idle_closing.between_checks()
            try:
                await self.close_idle()
            except Exception:  # noqa: BLE001 - the next check tries again
                _LOG.warning("Closing idle browsers failed", exc_info=True)

    def form_asked(self) -> None:
        """A Secure Form is asked of the user on the selected browser's page: a run's end then keeps
        its Chrome, until a fill or the task's next run, or for as long as a parked page."""
        if self._idle_closing.when_its_run_ends:
            self.current.form_waits_until = self._clock() + self._parked

    def form_answered(self) -> None:
        self.current.form_waits_until = 0.0

    async def _closable(self, entry: OwnedBrowser, used_before: float) -> bool:
        return (
            entry.used <= used_before
            and entry.form_waits_until <= self._clock()
            and not entry.requests
            and not entry.turns.held()
            and entry.control.holder == "atlas"
            and not entry.browser.has_parked()
            and entry.task_id is not None
            and not await self.in_use(entry.task_id)
        )

    async def _close_idle(self, entry: OwnedBrowser) -> None:
        if (form := await self._form_to_carry(entry)) is not None and form.fields:
            self._keep_form(entry.task_id, form)
        try:
            await entry.browser.close()
        finally:
            try:
                if entry.display:
                    await entry.display.close()
            finally:
                self._owned.pop(entry.task_id, None)
        if self._idle_closing.drops_caches:
            await asyncio.to_thread(drop_caches, self.root(entry.task_id) / "browser-profile")

    def carry_over_old_sign_ins(self) -> None:
        """Begin carrying older task profiles' sign-ins into the saved sign-ins, unless done;
        browsers starting meanwhile wait for it. Call as the service starts."""
        start_carrying_over(self._data, self.sign_ins, chrome=self._chrome)

    async def stop_carrying_over(self) -> None:
        """Stop carrying over, if it runs; the next start does it again."""
        if (carrying := self.sign_ins.carrying_over) is not None:
            carrying.cancel()
            await asyncio.wait({carrying})

    def _keep_form(self, task_id: str | None, form: TabForm) -> None:
        self._kept_forms.pop(task_id, None)
        self._kept_forms[task_id] = form
        while len(self._kept_forms) > _KEPT_FORMS:
            del self._kept_forms[next(iter(self._kept_forms))]

    async def _snapshot_shown_form(self, entry: OwnedBrowser) -> None:
        if (
            not entry.shown
            or entry.closed_by_the_user
            or not entry.browser.running
            or entry.mutex.locked()
        ):
            return
        with contextlib.suppress(Exception):
            form = await entry.browser.screen.form()
            if form is None:
                return
            cleaned = form.without(self.held_fill_values())
            if cleaned.fields:
                self._keep_form(entry.task_id, cleaned)
            else:
                self._kept_forms.pop(entry.task_id, None)

    async def keep_saving_sign_ins(self) -> None:
        """Write each running, unfrozen browser's sign-in changes every few seconds, and keep a
        snapshot of each shown window's form so closing it when Chrome quits carries it along."""
        while True:
            await asyncio.sleep(self._save_every)
            for entry in list(self._owned.values()):
                if not entry.frozen and entry.browser.running:
                    await entry.browser.save_sign_ins()
                    await self._snapshot_shown_form(entry)

    def _idle(self, entry: OwnedBrowser, now: float) -> bool:
        return (
            not entry.requests
            and not entry.turns.held()
            and entry.control.holder != "rep"
            and not entry.shown
            and now - entry.used >= self._freeze_after
        )

    async def _room(self) -> None:
        if len(self._owned) < self._limit:
            return
        idle = [
            e
            for e in self._owned.values()
            if not e.requests
            and not (e.control.holder == "rep" and (e.shown or self._this_computer is not None))
            and e.form_waits_until <= self._clock()
            and (
                e.control.holder == "rep"
                or not self.leases.active(e.task_id)
                and not e.turns.held()
            )
        ]
        if not idle:
            raise DisplayBusy("All task displays are in use; wait for a task to release one.")
        await self._close_idle(min(idle, key=lambda item: item.used))

    def root(self, task_id: str | None) -> Path:
        if task_id is None:
            return self._data
        return self._data / "tasks" / task_digest(task_id)

    def control(self, task_id: str | None) -> Control:
        if task_id not in self._controls:
            self._controls[task_id] = Control(state_file=self.root(task_id) / "control.json")
        return self._controls[task_id]

    def showing(self, task_id: str | None, browser: Browser) -> bool:
        """Whether the task's Chrome is still shown in `browser`: no Take over since started
        another in its place."""
        entry = self._owned.get(task_id)
        return entry is not None and entry.shown and entry.browser is browser

    def window_open(self, task_id: str | None) -> bool:
        entry = self._owned.get(task_id)
        return entry is not None and entry.window_open

    def browser_of(self, task_id: str | None) -> Browser | None:
        """The task's Chrome, running or not, if it has one; never starts one."""
        entry = self._owned.get(task_id)
        return entry.browser if entry else None

    async def close_left_over(self) -> None:
        profiles = [self._data / "browser-profile", *self._data.glob("tasks/*/browser-profile")]
        await asyncio.gather(*(close_left_over(profile) for profile in profiles))

    def held_by_the_user_on_disk(self) -> list[str | None]:
        roots: list[tuple[str | None, Path]] = [(None, self._data)]
        for named in (self._data / "tasks").glob("*/task-id"):
            roots.append((named.read_text(), named.parent))
        return [
            task_id
            for task_id, root in roots
            if (root / "control.json").is_file() and self.control(task_id).holder == "rep"
        ]

    def window_closed(self, task_id: str | None) -> bool:
        """Whether the task has no shown window the user left open: its Chrome quit or never
        started, or the user closed the window while Chrome runs on (a Mac)."""
        entry = self._owned.get(task_id)
        if entry is None or not entry.browser.running:
            return True
        return entry.shown and entry.closed_by_the_user

    def running(self, task_id: str | None) -> bool:
        """Whether the task's Chrome is running now; never starts one."""
        entry = self._owned.get(task_id)
        return entry is not None and entry.browser.running

    def page_url(self, task_id: str | None) -> str:
        entry = self._owned.get(task_id)
        return entry.browser.page_url if entry else ""

    def downloading(self, task_id: str | None) -> bool:
        """Whether the task's Chrome is saving a download now."""
        entry = self._owned.get(task_id)
        return entry is not None and any(
            row.state == "progressing" for row in entry.browser.transfers.status().downloads
        )

    def live_page_url(self, task_id: str | None) -> str:
        """The address the task's tab in front shows now, one the user opened included."""
        entry = self._owned.get(task_id)
        return entry.browser.live_url if entry else ""

    def session_id(self, task_id: str | None) -> str | None:
        entry = self._owned.get(task_id)
        return entry.session_id if entry else None

    def challenge_counts(self) -> ChallengeCounts:
        """Every browser's challenges, added together."""
        merged = ChallengeCounts(days={})
        for path in [self._data, *(self._data / "tasks").glob("*")]:
            add_counts(merged, ChallengeLog(path).counts())
        return merged

    async def _new(self, task_id: str | None, *, shown: bool = False) -> OwnedBrowser:
        root = self.root(task_id)
        if task_id is not None:
            root.mkdir(parents=True, exist_ok=True)
            (root / "task-id").write_text(task_id)
        control = self.control(task_id)
        display = None
        if task_id is not None and not self._headless:
            used = {
                entry.display.environment["DISPLAY"]
                for entry in self._owned.values()
                if entry.display
            }
            number = next(n for n in range(100, 100 + self._limit) if f":{n}" not in used)
            owner: str = task_id
            display = Display(
                root / "display",
                number,
                desktop=self._desktop,
                launch=lambda app: self._launch(owner, app),
            )
        browser = self._browser(task_id, display, self._place(), shown=shown)
        try:
            if display:
                await display.start()
            await self._start(browser)
            if self._invalidate_new:
                browser.invalidate()
        except BaseException:
            await browser.close()
            if display:
                await display.close()
            raise
        if (form := self._kept_forms.pop(task_id, None)) is not None:
            await browser.screen.fill(form)
        if shown:
            self._hand_back_when_closed(browser, task_id)
        return OwnedBrowser(
            task_id,
            browser,
            control,
            Turns(wait_at_most=self._wait, quiet_after=self._quiet),
            asyncio.Lock(),
            self._clock(),
            display,
            display.socket if display else self._legacy_screen if task_id is None else None,
            shown=shown,
        )

    def _route(self) -> BrowsingRoute:
        return self.proxy.route.name if self.proxy else "cloud"

    def _place(self) -> Place:
        known = self.cloud_exit.known if self.cloud_exit else None
        return where(self._route(), self._rep_clock.zone, known)

    async def _start(self, browser: Browser) -> None:
        try:
            await browser.start()
        except ChromeError as error:
            if self._this_computer is None:
                raise
            _LOG.warning("Atlas's Chrome can't start: %s", error)
            raise ChromeCantStart(chrome_cant_start()) from error

    def _browser(
        self, task_id: str | None, display: Display | None, place: Place, *, shown: bool = False
    ) -> Browser:
        control = self.control(task_id)
        return Browser(
            self.root(task_id),
            headless=self._headless and not shown,
            shown=shown,
            user_agent=self._user_agent,
            chrome=self._chrome,
            task_id=task_id,
            proxy=self.proxy,
            give_up_after=self._give_up_after,
            control_epoch=lambda: control.authority * 4294967296 + self.leases.fence(task_id),
            automation_allowed=lambda: control.holder == "atlas",
            parked_for=self._parked,
            sign_ins=self.sign_ins,
            manager_states=self.manager_states,
            signer=self._signer,
            downloads=self._downloads.get(task_id),
            environment=display.environment if display else None,
            place=place,
        )

    def retained(self) -> list[str]:
        """Only task-owned displays may retain processes through hibernation."""
        if None in self._owned:
            raise NotAllowed("A legacy browser cannot preserve memory during sleep.")
        return [task_id for task_id in self._owned if task_id is not None]

    def checkpoint(self) -> None:
        for owner in self._owned.values():
            owner.browser.checkpoint()

    def invalidate(self) -> None:
        self._invalidate_new = True
        for owner in self._owned.values():
            owner.browser.invalidate()
            owner.control.invalidate()

    async def _launch(self, task_id: str, app: DockApp) -> None:
        if self.launcher is None:
            raise NotAllowed("The dock isn't connected to the service.")
        await self.launcher(task_id, app)

    def handed_over(self, task_id: str | None) -> None:
        """Take over: a challenge on the task's page is counted handed over to the user. Never
        allocates a browser."""
        if owner := self._owned.get(task_id):
            owner.browser.challenges.handed_over()

    async def suspend_dialogs(self, task_id: str | None) -> None:
        """Private control never allocates a browser just to stop an observer."""
        if owner := self._owned.get(task_id):
            await owner.browser.suspend_dialogs()

    async def forget(self, task_id: str) -> None:
        async with self._lock:
            entry = self._owned.get(task_id)
            if entry:
                await entry.control.retire()
                async with entry.mutex:
                    await entry.browser.close()
                    if entry.display:
                        await entry.display.close()
                self._owned.pop(task_id, None)
            self._controls.pop(task_id, None)
            self._waiting.pop(task_id, None)
            self._downloads.pop(task_id, None)
            self._kept_forms.pop(task_id, None)

    async def close(self) -> None:
        """Close every display, retaining leases/control but never caching a closed browser."""
        failure: Exception | None = None
        async with self._lock:
            self._kept_forms.clear()
            for task_id, entry in list(self._owned.items()):
                try:
                    try:
                        await entry.browser.close()
                    finally:
                        if entry.display:
                            await entry.display.close()
                except Exception as error:  # noqa: BLE001 - finish cleanup, then propagate the failure
                    if failure is None:
                        failure = error
                finally:
                    self._owned.pop(task_id, None)
        if failure is not None:
            raise failure


async def _never(_: str) -> bool:
    return False
