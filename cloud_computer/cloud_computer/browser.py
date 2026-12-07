"""One task's Chrome: guarded browser-use actions and confirmed tab closure, with telemetry off."""

import os
import tempfile

os.environ.setdefault(  # Windows has no user ID, but a temporary folder of each user's own
    "BROWSER_USE_CONFIG_DIR",
    os.path.join(tempfile.gettempdir(), f"atlas-cloud-computer-{getattr(os, 'getuid', int)()}"),
)
os.environ["ANONYMIZED_TELEMETRY"] = "false"
os.environ["BROWSER_USE_CLOUD_SYNC"] = "false"
os.environ["BROWSER_USE_VERSION_CHECK"] = "false"
os.environ["BROWSER_USE_SETUP_LOGGING"] = "false"

import asyncio  # browser_use reads the switches above on import
import time
from collections.abc import Awaitable, Callable, Sequence
from functools import partial
from pathlib import Path
from typing import Literal

from browser_use.browser.events import (
    CloseTabEvent,
    NavigateToUrlEvent,
    SelectDropdownOptionEvent,
    SendKeysEvent,
    SwitchTabEvent,
)
from browser_use.dom.views import (  # pyright: ignore[reportMissingTypeStubs] - browser_use ships no type stubs
    EnhancedDOMTreeNode,
)
from cdp_use.cdp.target.types import TargetInfo

from cloud_computer import browser_session_state
from cloud_computer.browser_capture_checks import check_capture
from cloud_computer.browser_checkpoint import checkpoint, page_note, saved_url
from cloud_computer.browser_diagnostics import Diagnostics
from cloud_computer.browser_downloads import Transfers
from cloud_computer.browser_element_clicks import ElementClicks
from cloud_computer.browser_errors import (
    NAVIGATION_FAILED,
    TOOK_OVER,
    tab_target,
)
from cloud_computer.browser_errors import BrowserRefusal as BrowserRefusal
from cloud_computer.browser_errors import ElementGone as ElementGone
from cloud_computer.browser_errors import MustPropose as MustPropose
from cloud_computer.browser_errors import NoSuchFile as NoSuchFile
from cloud_computer.browser_errors import NotAllowed as NotAllowed
from cloud_computer.browser_errors import PageNotOpened as PageNotOpened
from cloud_computer.browser_errors import PageStuck as PageStuck
from cloud_computer.browser_errors import RepTookOver as RepTookOver
from cloud_computer.browser_evidence import focused_presses, inspect_target
from cloud_computer.browser_forms import Edit, edit_field, select_many, still_held
from cloud_computer.browser_history import history_move, landing_url
from cloud_computer.browser_interactions import drag_onto
from cloud_computer.browser_interactions import scroll as scroll_page
from cloud_computer.browser_operations import answering_tab, perform
from cloud_computer.browser_parking import ParkedPages
from cloud_computer.browser_password_managers import BrowserManagers
from cloud_computer.browser_pixels import Frame, Pixels
from cloud_computer.browser_private_input import PrivateInput
from cloud_computer.browser_proxy import BrowserProxy
from cloud_computer.browser_reading import Reading
from cloud_computer.browser_references import References
from cloud_computer.browser_regions import Regions
from cloud_computer.browser_resources import Resources
from cloud_computer.browser_run_code import WORKER_KILLED_AFTER_SECONDS, Ran, answer, run_on
from cloud_computer.browser_settle import Signals
from cloud_computer.browser_sign_ins import BrowserSignIns
from cloud_computer.browser_startup import ReadySession as BrowserSession
from cloud_computer.browser_startup import process_event, session_for, stop_for_good
from cloud_computer.browser_uploads import Attachments, attach
from cloud_computer.browser_visual_inputs import VisualInputs
from cloud_computer.browser_wait import wait_for
from cloud_computer.browsing_place import Place
from cloud_computer.challenges import Attempt, ChallengeLog
from cloud_computer.chrome import Chrome
from cloud_computer.contracts import (
    BrowserGestureRequest,
    Page,
    PageText,
    Parked,
    Picture,
    RunCodeAnswer,
    SendOutcome,
    Tab,
    WaitOutcome,
)
from cloud_computer.credentials import (
    FOCUSED,
    SENSITIVE_ELEMENT,
    within,
)
from cloud_computer.files import Files
from cloud_computer.held_fills import HeldFills
from cloud_computer.page_calls import call_on, evaluate
from cloud_computer.parking import PRESSES, pressed_key, refuse_send, typed_key
from cloud_computer.password_managers import ManagerStates
from cloud_computer.sign_ins import SignIns
from cloud_computer.web_bot_auth import Signer


class Browser:
    """One task's Chrome, persistent sign-ins, guarded actions, private work root and downloads
    folder."""

    def __init__(
        self,
        data_dir: Path,
        *,
        headless: bool,
        chrome: Path | None = None,
        give_up_after: float = 25.0,
        control_epoch: Callable[[], int] = lambda: 0,
        automation_allowed: Callable[[], bool] = lambda: True,
        parked_for: float = 7200.0,
        environment: dict[str, str] | None = None,
        task_id: str | None = None,
        proxy: BrowserProxy | None = None,
        sign_ins: SignIns | None = None,
        manager_states: ManagerStates | None = None,
        signer: Signer | None = None,
        downloads: tuple[Path, str] | None = None,
        place: Place | None = None,  # where it browses from, whose clock its Chrome keeps
        user_agent: str | None = None,  # what its Chrome calls itself, Chrome's own unless given
        shown: bool = False,
    ) -> None:
        os.environ["BROWSER_USE_CONFIG_DIR"] = str(data_dir / "browser-use")
        own_downloads = downloads is None
        self.downloads, named = downloads or (data_dir / "downloads", "downloads")
        self.work = data_dir / "work" if own_downloads else None
        self._shown = not headless
        self._chrome = Chrome(
            data_dir / "browser-profile",
            headless=headless,
            executable=chrome,
            environment={**(environment or {}), **(place.environment() if place else {})},
            task_id=task_id,
            proxy_flags=proxy.chrome_flags() if proxy else (),
            leave_out=manager_states.left_out if manager_states else frozenset,
            signer=signer,
            languages=place.languages if place else (),
            user_agent=user_agent,
            shown=shown,
        )
        self.place = place
        self._proxy = proxy
        self._give_up_after = give_up_after
        self._control_epoch = control_epoch
        self._parking = ParkedPages(
            self._started,
            self._dispatched,
            self._fresh_tab,
            control_epoch,
            give_up_after,
            parked_for,
            self._element,
        )
        self.diagnostics = Diagnostics(self._started, control_epoch, automation_allowed)
        self.transfers = Transfers(
            data_dir, self.downloads, control_epoch, automation_allowed, named=named
        )
        self._attachments = Attachments(data_dir / "upload-staging")
        self.references = References(data_dir / "browser-references.json")
        self.challenges = ChallengeLog(data_dir)
        self._attempting: Attempt = None
        self._add_actions(control_epoch, give_up_after, proxy)
        self._session: BrowserSession | None = None
        self._sign_ins = BrowserSignIns(sign_ins) if sign_ins else None
        self.managers = BrowserManagers(
            manager_states,
            data_dir / "browser-profile",
            self._chrome,
            self._started,
            self._off_parked_tabs,
            self._element,
            give_up_after,
        )
        self._last_url = ""
        self._page_state = page_note(data_dir)

    def _add_actions(
        self, control_epoch: Callable[[], int], give_up_after: float, proxy: BrowserProxy | None
    ) -> None:
        self.pixels = Pixels(self._pixel_frame, self._pixel_target, self._control_epoch)
        self.visual = VisualInputs(
            self.pixels,
            self.transfers,
            self._act,
            self._dispatched,
            lambda: self._parking.targets,
            self._control_epoch,
        )
        self.resources = Resources(
            self._started,
            self._resource_node,
            self.check_capture,
            self._act,
            self.transfers,
            control_epoch,
            give_up_after,
            proxy,
        )
        self.regions = Regions(
            self._started,
            self.snapshot,
            self.check_capture,
            self.references,
            control_epoch,
            give_up_after,
        )
        self._clicks = ElementClicks(
            self._started,
            self._element,
            self._validate_evidence,
            self._dispatched,
            self._act,
            self.transfers,
            self.pixels,
            lambda: self._parking.targets,
            control_epoch,
        )
        self.private = PrivateInput(
            self._started,
            self._off_parked_tabs,
            self._validate_evidence,
            self._element,
            self._dispatched,
            self._read,
            self.check_capture,
            give_up_after,
        )

    @property
    def page_url(self) -> str:
        """The address of the last web page Atlas read ("" before any)."""
        return self._last_url

    @property
    def live_url(self) -> str:
        """The address the tab in front shows as Chrome last said, else the last page read."""
        manager = self._session.session_manager if self._session else None
        target = manager.get_focused_target() if manager else None
        return target.url if target else self._last_url

    @property
    def held_fills(self) -> HeldFills | None:
        """What private fills left in this Chrome's pages; None while it isn't running."""
        return self._session.held_fills if self._session else None

    @property
    def running(self) -> bool:
        """Check the owned process, without probing tab or transport health."""
        return self._chrome.running

    async def start(self) -> None:
        self.downloads.mkdir(parents=True, exist_ok=True)
        if self.work is not None:
            self.work.mkdir(parents=True, exist_ok=True)
        if self._sign_ins:
            await self._sign_ins.before_start()
        await self.managers.before_start()
        cdp_url = await self._chrome.start()
        await self._attachments.discard_abandoned()
        self._session = session_for(cdp_url, self.downloads)
        session = self._session
        session.dialogs.bind(self._control_epoch)
        await session.start()
        await self.transfers.bind(session)
        if self._sign_ins:
            async with asyncio.timeout(self._give_up_after):
                await self._sign_ins.load(session)
        if url := saved_url(self._page_state):
            await self._dispatched(
                session, NavigateToUrlEvent(url=url, event_timeout=self._give_up_after)
            )
            self._last_url = url
        if self._shown and (focus := session.agent_focus_target_id):
            # Chrome can open its window on another tab than the one browser-use works in.
            await session.cdp_client.send.Target.activateTarget(params={"targetId": focus})

    @property
    def devtools_socket(self) -> str:
        """Chrome's browser-wide remote-control socket ("" before it starts), for a second
        connection beside browser-use's own."""
        return self._chrome.browser_socket

    @property
    def front_tab(self) -> str | None:
        """The tab Atlas works in; None before Chrome starts."""
        return self._session.agent_focus_target_id if self._session else None

    @property
    def layout(self) -> tuple[int, int, float] | None:
        """The width, height and pixel ratio browser-use lays Atlas's pages out at, None when the
        page takes the window's own size."""
        profile = self._session.browser_profile if self._session else None
        if profile is None or profile.no_viewport or profile.viewport is None:
            return None
        viewport = profile.viewport
        return viewport.width, viewport.height, profile.device_scale_factor or 1.0

    async def bring_to_front(self, target_id: str) -> None:
        """Atlas works in tab `target_id` from now on, unless it is parked, gone or already
        Atlas's."""
        session = self._session
        if (
            session is None
            or target_id == session.agent_focus_target_id
            or target_id in self._parking.targets
            or target_id not in {target for target, _ in await self._open_tabs()}
        ):
            return
        await self._dispatched(session, SwitchTabEvent(target_id=target_id))

    def when_window_closed(self, told: Callable[[], None]) -> None:
        """Tell `told` once the user closes this started Chrome's window: its last tab closes
        (`ReadySession`), or Chrome quits with it (`Chrome.when_quit`)."""
        heard = False

        def once() -> None:
            nonlocal heard
            if not heard:
                heard = True
                told()

        self._started().when_window_closed(once)
        self._chrome.when_quit(once)

    async def save_sign_ins(self, *, closing: bool = False) -> None:
        """Write this browser's sign-in changes to the saved sign-ins (`BrowserSignIns.save`)."""
        if self._session is not None and self._sign_ins is not None:
            await self._sign_ins.save(self._session, closing=closing, longest=self._give_up_after)

    def checkpoint(self) -> None:
        """Persist the last safe page address without closing the running Chrome."""
        checkpoint(self._page_state, self._last_url)

    def invalidate(self) -> None:
        """Sleep invalidates visual authority even when a monotonic clock did not advance."""
        self.pixels.clear()
        self.diagnostics.clear()
        self.references.clear()
        self.regions.clear()
        self._parking.clear()
        self._needs_observation = True

    async def close(self) -> None:
        await self.save_sign_ins(closing=True)
        await self.managers.save(theirs=False)
        self.diagnostics.clear()
        session, self._session = self._session, None
        if session is None:
            try:
                await self._chrome.close()
            finally:
                await self._close_dependents()
            return
        session.held_fills.close()
        stopped = session.event_bus
        try:
            self.checkpoint()
        finally:
            try:
                try:
                    await session.dialogs.suspend()
                finally:
                    await session.stop()
            finally:
                try:
                    await self._chrome.close()
                finally:
                    try:
                        await stop_for_good(stopped, session.event_bus)
                    finally:
                        await self._close_dependents()

    async def _close_dependents(self) -> None:
        try:
            await self.transfers.close()
        finally:
            try:
                await self._attachments.close()
            finally:
                await self.diagnostics.close()

    async def navigate(self, url: str, *, new_tab: bool = False) -> Page:
        """Open `url` in the tab in front (or a new tab in front, with `new_tab`) and read it;
        PageNotOpened when Chrome can't. Waits for its document to be parsed, not loaded: a heavy
        page's load event may never come."""
        event = NavigateToUrlEvent(
            url=url,
            new_tab=new_tab,
            wait_until="domcontentloaded",
            event_timeout=self._give_up_after,
        )

        async def go(session: BrowserSession) -> None:
            try:
                await self._dispatched(session, event)
            except RuntimeError as error:
                if not str(error).startswith(NAVIGATION_FAILED):
                    raise
                reason = str(error).removeprefix(NAVIGATION_FAILED)
                reason = self._proxy.explain(url, reason) if self._proxy else reason
                raise PageNotOpened(f"Couldn't open {url}: {reason}") from None

        return await self._act(go)

    async def snapshot(self) -> Page:
        """Observe the current page with references bound to its captured nodes and target."""
        return await self._act(None)

    async def evidence(
        self,
        ref: int | None,
        *,
        target: int | None = None,
        key: str | None = None,
        text: str | None = None,
    ) -> dict[str, object]:
        """Observe the selected task's target/form, refusing protected credential capture: the
        element `ref` (and a drag's `target`), or, with no `ref`, the focused one `key` is pressed
        on.

        The digest is validated again immediately before browser input dispatch.
        """
        session = self._started()
        await browser_session_state.private_page(session, self._give_up_after)
        return await inspect_target(
            session,
            self._resource_node,
            ref,
            target=target,
            seconds=self._give_up_after,
            key=key,
            text=text,
        )

    async def _validate_evidence(
        self,
        ref: int | None,
        expected: str | None,
        *,
        target: int | None = None,
        key: str | None = None,
        text: str | None = None,
    ) -> None:
        evidence = await self.evidence(ref, target=target, key=key, text=text) if expected else None
        if evidence and evidence["digest"] != expected:
            raise ElementGone(
                "The action target or form changed after its scope was checked. "
                "Read and check it again."
            )

    async def click(
        self,
        ref: int,
        expected: str | None = None,
        *,
        mode: str = "click",
        modifiers: Sequence[str] = (),
        checked: bool | None = None,
        hold_ms: int | None = None,
    ) -> Page:
        return await self._clicks.run(
            ref, expected, mode=mode, modifiers=modifiers, checked=checked, hold_ms=hold_ms
        )

    async def read(self, start: int = 0) -> PageText:
        return await self._reading().read(start)

    async def search(
        self,
        pattern: str,
        *,
        regex: bool = False,
        case_sensitive: bool = False,
        scope: str | None = None,
        most: int = 25,
    ) -> str:
        return await self._reading().search(
            pattern, regex=regex, case_sensitive=case_sensitive, scope=scope, most=most
        )

    async def find(self, selector: str, attributes: list[str] | None, most: int = 50) -> str:
        return await self._reading().find(selector, attributes, most)

    async def options(self, ref: int) -> str:
        return await self._reading().options(ref)

    async def pdf(self, *, landscape: bool = False) -> bytes:
        return await self._reading().pdf(landscape=landscape)

    async def drag(self, ref: int, target: int, expected: str | None = None) -> Page:
        """Drag element `ref` onto element `target` as a hand would (`interactions.drag`)."""

        async def drag(session: BrowserSession) -> None:
            await self._validate_evidence(ref, expected, target=target)
            await drag_onto(
                session, await self._element(session, ref), await self._element(session, target)
            )

        return await self._act(drag, attempt="pointer")

    async def type(
        self, ref: int, text: str, expected: str | None = None, *, append: bool = False
    ) -> Page:
        edits: list[Edit] = []
        ours = still_held(self._control_epoch)

        async def type_(session: BrowserSession) -> None:
            await self._validate_evidence(ref, expected, text=text)
            node = await self._element(session, ref)
            if await call_on(session, node.backend_node_id, SENSITIVE_ELEMENT) == "yes":
                raise RepTookOver("Credential fields require Take over and explicit Hand back.")
            refuse_send(
                await call_on(session, node.backend_node_id, PRESSES, typed_key(text)),
                "Typing that",
            )
            self.pixels.clear()
            field = partial(edit_field, dispatch=self._dispatched, ours=ours)
            edits.append(await field(session, node, text, append=append))

        return await self._act(type_, edits=edits, attempt="keys")

    async def select(
        self,
        ref: int,
        option: str | None,
        expected: str | None = None,
        *,
        options: list[str] | None = None,
    ) -> Page:
        edits: list[Edit] = []

        async def select(session: BrowserSession) -> None:
            await self._validate_evidence(ref, expected)
            node = await self._element(session, ref)
            self.pixels.clear()
            if options is not None:
                edits.append(await select_many(session, node, options))
            elif option is not None:
                await self._dispatched(session, SelectDropdownOptionEvent(node=node, text=option))

        return await self._act(select, edits=edits)

    async def run_code(self, code: str) -> RunCodeAnswer:
        """browser_run_code: one Playwright function on the page in front (`browser_run_code`)."""
        ran: list[Ran] = []
        ours = still_held(self._control_epoch)
        page = await self._act(
            lambda s: run_on(s, code, self._give_up_after, ran, self.transfers.reassert, ours),
            attempt="pointer",
            seconds=self._give_up_after + WORKER_KILLED_AFTER_SECONDS,
        )
        return answer(page, ran[0] if ran else Ran())

    async def press(self, key: str, expected: str | None = None) -> Page:
        if getattr(self, "_needs_observation", False):
            raise ElementGone("Read the page again after recovery before acting.")

        async def press(session: BrowserSession) -> None:
            page = await session.must_get_current_page()
            await self._validate_evidence(None, expected, key=key)
            focused = await evaluate(page, FOCUSED)
            if focused == "yes":
                raise RepTookOver("Credential fields require Take over and explicit Hand back.")
            refuse_send(await focused_presses(page, pressed_key(key)), f"Pressing {key}")
            await self._dispatched(session, SendKeysEvent(keys=key))

        return await self._act(press, attempt="keys")

    async def scroll(
        self,
        direction: Literal["up", "down", "left", "right"],
        pages: float = 1.0,
        ref: int | None = None,
        to_text: str | None = None,
    ) -> Page:
        async def scroll(session: BrowserSession) -> None:
            node = await self._element(session, ref) if ref is not None and not to_text else None
            await scroll_page(session, self._dispatched, direction, pages, node, to_text)

        return await self._act(scroll)

    async def wait(self, text: str | None, ref: int | None, state: str, seconds: float) -> Page:
        outcome: WaitOutcome | None = None

        async def observe(session: BrowserSession) -> None:
            nonlocal outcome
            node = await self._element(session, ref) if ref is not None else None
            outcome = await wait_for(
                session,
                text=text,
                node=node,
                state=state,
                seconds=min(seconds, max(0, self._give_up_after - 1)),
            )

        page = await self._act(observe)
        return page.model_copy(update={"wait": outcome})

    async def history(self, action: str) -> Page:
        """Deliberately go back, forward or refresh; never replay a page action for recovery."""
        return await self._act(
            history_move(action, self._dispatched, (self.pixels, self.references))
        )

    async def landing_url(self, action: str) -> str:
        """Where `action` (back, forward or refresh) would land in the tab in front."""
        return await landing_url(self._started(), action) if self._session else ""

    async def suspend_dialogs(self) -> None:
        """Take over: observers stop, and what the private fill typed is the user's from now on."""
        if self._session is not None:
            self._session.held_fills.disown()
        await self.diagnostics.close()
        if self._session is not None:
            await self._session.dialogs.suspend()

    async def check_capture(self) -> None:
        await check_capture(self._started(), self._give_up_after)

    async def picture(self, *, whole_page: bool = False, numbered: bool = False) -> Picture:
        return await self._reading().picture(whole_page=whole_page, numbered=numbered)

    async def _pixel_target(self, x: int, y: int) -> str:
        return await self._reading().pixel_target(x, y)

    async def gesture_evidence(
        self, request: BrowserGestureRequest, fence: int
    ) -> dict[str, object]:
        """Bound one full visual-path scope read by the configured browser operation budget."""
        try:
            async with within(self._give_up_after):
                return await self.visual.evidence(self._started(), request, fence)
        except TimeoutError:
            raise PageStuck(
                "Gesture evidence did not settle in time; observe the browser again."
            ) from None

    async def _pixel_frame(self) -> Frame:
        return await self._reading().pixel_frame()

    async def park(
        self,
        ref: int | None,
        *,
        at: tuple[int, int] | None = None,
        typed: tuple[int, str] | None = None,
    ) -> Parked:
        self._parking.expire()
        await self._off_parked_tabs(self._started())
        return await self._parking.park(ref, at=at, typed=typed)

    async def send_parked(self, parked_id: str, edits: dict[str, str]) -> SendOutcome:
        return await self._parking.send(parked_id, edits)

    async def release_parked(self, parked_id: str) -> None:
        await self._parking.release(parked_id)

    async def show_parked(self, parked_id: str) -> bool:
        return await self._parking.show(parked_id)

    def has_parked(self) -> bool:
        return self._parking.has()

    async def tabs(self) -> list[Tab]:
        return await browser_session_state.tabs(self._started())

    async def _open_tabs(self) -> list[tuple[str, TargetInfo]]:
        return await browser_session_state.open_tabs(self._started())

    async def switch_tab(self, tab: int) -> Page:
        target_id = await self._tab_target(tab)

        async def switch(session: BrowserSession) -> None:
            await self._dispatched(session, SwitchTabEvent(target_id=target_id))

        return await self._act(switch)

    async def close_tab(self, tab: int) -> list[Tab]:
        """Return open tabs after confirmed closure; PageStuck if Chrome never confirms it."""
        deadline = time.monotonic() + self._give_up_after
        session = self._started()
        target_id = await self._tab_target(tab)
        if target_id == session.agent_focus_target_id and self._parking.targets:
            # Onto a fresh tab first: left to pick one itself, browser-use may pick a parked one.
            await self._fresh_tab(session)
        await self._dispatched(session, CloseTabEvent(target_id=target_id))
        await session.wait_until_closed(target_id, deadline=deadline)
        return await self.tabs()

    async def upload(
        self,
        ref: int,
        path: str | None,
        *,
        paths: list[str] | None = None,
        files: Files | None = None,
        expected: str | None = None,
    ) -> Page:
        """Select staged task files without submitting; [] clears the complete selection."""
        before = self._control_epoch()
        edits: list[Edit] = []

        async def check() -> None:
            await self._validate_evidence(ref, expected)
            if self._control_epoch() != before:
                raise RepTookOver(TOOK_OVER)

        async def upload(session: BrowserSession) -> None:
            async with self._attachments.stage(
                files or Files(self.downloads, self.work),
                paths if paths is not None else [path] if path is not None else [],
            ) as copies:
                await check()
                node = await self._element(session, ref)
                self.pixels.clear()
                edits.append(await attach(session, node, copies, check))

        return await self._act(upload, edits=edits)

    async def _act(
        self,
        action: Callable[[BrowserSession], Awaitable[None]] | None,
        *,
        edits: Sequence[Edit] = (),
        attempt: Attempt = None,
        seconds: float | None = None,
    ) -> Page:
        before = self._control_epoch()
        if attempt == "pointer":
            self.challenges.may_try()
        self._attempting = attempt
        known = {row.id for row in self.transfers.status().downloads}
        try:
            page = await perform(
                self._started(),
                action,
                edits,
                self._give_up_after if seconds is None else seconds,
                self._off_parked_tabs,
                self._answering_tab,
                self._read,
                Signals(self.diagnostics.traffic, lambda: self.transfers.arriving(known)),
            )
        except BrowserRefusal as refused:
            if self._control_epoch() != before and not isinstance(refused, RepTookOver):
                raise RepTookOver(TOOK_OVER) from None
            raise
        finally:
            self._attempting = None
        if self._control_epoch() != before:
            raise RepTookOver(TOOK_OVER)
        return page

    async def dialog_evidence(self, identity: str) -> dict[str, object]:
        return await self._started().dialogs.evidence(identity)

    async def dialog(self, identity: str, accept: bool, expected: str | None) -> Page:
        pending = await self._started().dialogs.handle(identity, accept, expected)
        return pending or await self._act(None)

    async def _off_parked_tabs(self, session: BrowserSession) -> None:
        focus = session.agent_focus_target_id
        if focus in self._parking.targets:
            await self._fresh_tab(session)

        await self.diagnostics.bind(session)

    async def _fresh_tab(self, session: BrowserSession) -> None:
        await browser_session_state.fresh_tab(session, self._dispatched)

    async def _answering_tab(self, session: BrowserSession) -> str | None:
        return await answering_tab(session, self._last_url, self._give_up_after, self._dispatched)

    async def _read(self, session: BrowserSession, edit: Edit | None = None) -> Page:
        await self.diagnostics.bind(session)
        await self.transfers.bind(session)
        page = await self._reading().summary(edit)
        route = self._proxy.route.name if self._proxy else "cloud"
        challenge = page.challenge and page.challenge.model_copy(update={"route": route})
        page = page.model_copy(
            update={
                "download_status": self.transfers.status().downloads,
                "challenge": challenge,
                "time_zone": self.place.time_zone if self.place else None,
            }
        )
        if page.url.startswith(("http://", "https://")):
            self._last_url = page.url
        self.challenges.saw(page.url, page.challenge, after=self._attempting)
        self._needs_observation = False
        return page

    async def _resource_node(self, session: BrowserSession, ref: int) -> int:
        return (await self._element(session, ref)).backend_node_id

    async def _element(self, session: BrowserSession, ref: int) -> EnhancedDOMTreeNode:
        if getattr(self, "_needs_observation", False):
            raise ElementGone("Read the page again after recovery before acting.")
        node = self.references.resolve(ref, session.agent_focus_target_id)
        await call_on(session, node.backend_node_id, "function() { return ''; }")
        return node

    async def _tab_target(self, tab: int) -> str:
        return tab_target(await self._open_tabs(), tab, parked=self._parking.targets)

    async def _dispatched(self, session: BrowserSession, event: object) -> object:
        self.pixels.clear()
        return await process_event(session, event)

    async def set_pages_state(self, state: Literal["frozen", "active"]) -> None:
        await browser_session_state.set_pages_state(self._session, state, self._open_tabs)

    def _reading(self) -> Reading:
        return Reading(
            self._started(),
            self._give_up_after,
            self._off_parked_tabs,
            self._answering_tab,
            self._element,
            self._dispatched,
            self.references,
        )

    def _started(self) -> BrowserSession:
        if self._session is None:
            raise RuntimeError("The browser isn't started.")
        return self._session
