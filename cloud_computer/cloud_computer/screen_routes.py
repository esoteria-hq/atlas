"""Task-owned Screen tickets and private control; teaching is an explicit observer."""

import asyncio
import logging
from collections import defaultdict
from typing import Protocol

from fastapi import FastAPI, Response, WebSocket
from fastapi.responses import JSONResponse

from cloud_computer import keys
from cloud_computer.activity import Activity
from cloud_computer.answer_hiding import redact
from cloud_computer.browser import Browser, BrowserRefusal
from cloud_computer.browser_errors import FilledFields, RepTookOver
from cloud_computer.browsers import Browsers
from cloud_computer.computer import Computer
from cloud_computer.contracts import (
    ControlState,
    HandBack,
    Refusal,
    ScreenControl,
    ScreenTicket,
    ScreenTicketRequest,
    TaskSelection,
)
from cloud_computer.owned_browser import OwnedBrowser
from cloud_computer.page_screen import PageScreens
from cloud_computer.screen import Control, Tickets, bridge
from cloud_computer.site_holds import SiteHolds
from cloud_computer.teaching import Teaching
from cloud_computer.terminal import Terminal
from cloud_computer.this_computer import ThisComputer


class ScreenService(Protocol):
    @property
    def browsers(self) -> Browsers: ...
    @property
    def site_holds(self) -> SiteHolds: ...
    @property
    def computer(self) -> Computer: ...
    @property
    def teaching(self) -> Teaching: ...
    @property
    def terminal(self) -> Terminal: ...
    @property
    def activity(self) -> Activity: ...
    @property
    def tickets(self) -> Tickets: ...
    @property
    def this_computer(self) -> ThisComputer | None: ...


def add_screen_routes(app: FastAPI, service: ScreenService, key_hash: str) -> None:
    tickets = service.tickets
    pages = PageScreens(
        service.browsers, hidden=lambda text: redact(text, service.browsers.held_fill_values())
    )
    service.browsers.watched = pages.watched

    @app.post("/screen/ticket")
    async def screen_ticket(request: ScreenTicketRequest | None = None) -> Response:
        """On the user's own computer, the task's Atlas's Chrome need not be running: its Screen
        lights up when it starts."""
        if service.this_computer:
            return JSONResponse(
                ScreenTicket(
                    ticket=tickets.issue(request.task_id if request else None)
                ).model_dump()
            )
        if service.browsers.current.screen_socket is None:
            refusal = Refusal(error="This cloud computer has no screen to show.")
            return JSONResponse(refusal.model_dump(), status_code=503)
        return JSONResponse(
            ScreenTicket(ticket=tickets.issue(service.browsers.current.task_id)).model_dump()
        )

    @app.websocket("/screen")
    async def screen(viewer: WebSocket) -> None:
        """The virtual screen, or on the user's own computer the task's page, for a viewer with
        the key and an unused ticket; view-only until the user takes over."""
        task_id = tickets.owner(viewer.query_params.get("ticket"))
        allowed = keys.matches(viewer.headers.get("authorization"), key_hash) and tickets.redeem(
            viewer.query_params.get("ticket")
        )
        if not allowed:
            await viewer.close(code=4403)
            return
        if service.activity.sleeping:
            await viewer.close(code=4404)
            return
        await viewer.accept()
        if service.this_computer:
            if task_id is not None and service.browsers.leases.deleted(task_id):
                await viewer.close(code=4404)
                return
            await pages.serve(task_id, viewer, on_input=service.activity.touch)
            return
        await _bridged(service, task_id, viewer)

    _add_control_routes(app, service, pages)


def _add_control_routes(app: FastAPI, service: ScreenService, pages: PageScreens) -> None:
    """Who holds each task's mouse and keyboard, and the Take over and Hand back that move it."""

    @app.get("/screen/control")
    def screen_control(task_id: str | None = None) -> ScreenControl:
        control = service.browsers.control(task_id)
        return ScreenControl(
            holder=control.holder,
            epoch=control.epoch,
            shown=service.browsers.window_open(task_id),
        )

    one_move_at_a_time: defaultdict[str | None, asyncio.Lock] = defaultdict(asyncio.Lock)

    @app.post("/screen/show")
    async def show(request: TaskSelection | None = None) -> Response:
        """On the user's own computer, the task's Chrome in a window for the user to watch: Atlas
        keeps holding it and working in it, and only Take over gives it to the user."""
        task_id = request.task_id if request else None
        if service.this_computer is None:
            refusal = Refusal(error=SHOWN_ON_THE_SCREEN)
            return JSONResponse(refusal.model_dump(), status_code=409)
        async with one_move_at_a_time[task_id]:
            service.this_computer.check_screen()
            if service.browsers.keeps_what_atlas_typed(task_id):
                refusal = Refusal(error=KEEPS_WHAT_ATLAS_TYPED)
                return JSONResponse(refusal.model_dump(), status_code=409)
            await pages.sync_active_tab(task_id)
            await service.browsers.show(task_id)
            control = service.browsers.control(task_id)
            return JSONResponse(
                ControlState(holder=control.holder, epoch=control.epoch).model_dump()
            )

    @app.post("/screen/take-over")
    async def take_over(request: TaskSelection | None = None) -> ControlState:
        """The user takes the mouse and keyboard: their input reaches the screen, Atlas waits.
        On the user's own computer it reaches the page the Screen shows, or the window Show
        opened."""
        task_id = request.task_id if request else None
        async with one_move_at_a_time[task_id]:
            control = service.browsers.control(task_id)
            hold = await service.site_holds.take_over(
                task_id, service.browsers.page_url(task_id), once_held=control.interrupt
            )
            try:
                await service.teaching.stop_task(task_id, "Private Take over stopped teaching.")
                await control.take_over_safely()
                await _held_by_the_user(service, task_id, control)
            except BaseException:
                service.site_holds.release(hold)
                raise
            await service.browsers.suspend_dialogs(task_id)
            service.browsers.handed_over(task_id)
            await pages.taken_over(task_id)
            if session_id := service.browsers.session_id(task_id):
                await service.terminal.stop_apps(session_id)
            return ControlState(holder=control.holder, epoch=control.epoch)

    @app.post("/screen/hand-back")
    async def hand_back(request: HandBack | None = None) -> ControlState:
        task_id = request.task_id if request else None
        active_tab_id = request.active_tab_id if request else None
        async with one_move_at_a_time[task_id]:
            control = await _handed_back(
                service,
                pages,
                task_id,
                checked=not (request and request.declined),
                active_tab_id=active_tab_id,
            )
            return ControlState(holder=control.holder, epoch=control.epoch)

    async def hand_back_on_close(task_id: str | None, closed: Browser) -> None:
        async with one_move_at_a_time[task_id]:
            control = service.browsers.control(task_id)
            if not service.browsers.showing(task_id, closed):
                return
            if control.holder != "rep":
                await service.browsers.hide(task_id)
                return
            try:
                await _handed_back(service, pages, task_id, checked=False)
            finally:
                if control.holder == "rep":
                    await control.hand_back_safely()
                    service.site_holds.hand_back(task_id)

    service.browsers.hand_back_on_close = hand_back_on_close


logger = logging.getLogger(__name__)


async def _focus_active_tab(
    service: ScreenService, task_id: str | None, active_tab_id: str | None
) -> None:
    if not active_tab_id:
        return
    try:
        async with service.browsers.select(task_id, create=False) as owned:
            browser = getattr(owned, "browser", None)
            screen = getattr(browser, "screen", None)
            if screen is not None:
                await screen.bring_to_front(active_tab_id)
    except (RuntimeError, ValueError, KeyError, OSError):
        logger.debug("hand-back active_tab_id %s could not be focused", active_tab_id)


async def _handed_back(
    service: ScreenService,
    pages: PageScreens,
    task_id: str | None,
    *,
    checked: bool,
    active_tab_id: str | None = None,
) -> Control:
    control = service.browsers.control(task_id)
    if session_id := service.browsers.session_id(task_id):
        await service.terminal.stop_apps(session_id)
    await _focus_active_tab(service, task_id, active_tab_id)
    await pages.sync_active_tab(task_id)
    await _kept_from_the_user(service, task_id, checked=checked)
    await service.browsers.hide(task_id)
    await control.hand_back_safely()
    await pages.handed_back(task_id)
    service.site_holds.hand_back(task_id)
    return control


async def _bridged(service: ScreenService, task_id: str | None, viewer: WebSocket) -> None:
    try:
        async with service.browsers.select(task_id, create=False) as owned:
            if owned.screen_socket is None:
                await viewer.close(code=4404)
                return

            try:
                generation = service.activity.screen_generation
                await bridge(
                    viewer,
                    owned.screen_socket,
                    owned.control,
                    service.activity.touch,
                    may_input=lambda: not service.activity.sleeping,
                    disconnected=service.activity.sleep_event,
                    connected=lambda: (
                        not service.activity.sleeping
                        and generation == service.activity.screen_generation
                    ),
                )
            finally:
                await service.teaching.stop_task(
                    task_id, "The Screen disconnected. Observation stopped."
                )
    except BrowserRefusal:
        await viewer.close(code=4404)


async def _held_by_the_user(service: ScreenService, task_id: str | None, control: Control) -> None:
    try:
        await service.browsers.hold(task_id)
    except BaseException:
        await control.hand_back_safely()
        raise


async def _kept_from_the_user(
    service: ScreenService, task_id: str | None, *, checked: bool
) -> None:
    if _window_closed_by_the_user(service, task_id):
        if (closed := service.browsers.browser_of(task_id)) is not None:
            await closed.managers.save(theirs=True)
        return
    async with service.browsers.select(task_id) as owner, owner.mutex:
        if _window_closed_by_the_user(service, task_id):
            return
        if checked:
            await _holds_no_private_field(service, owner)
        await owner.browser.save_sign_ins()
        await owner.browser.managers.save(theirs=True)


def _window_closed_by_the_user(service: ScreenService, task_id: str | None) -> bool:
    """On the user's own computer, a window the user closed left no page to check or read, and no
    Chrome to start again for it: its sign-ins were written back as they changed
    (`Browsers.keep_saving_sign_ins_and_forms`)."""
    return service.this_computer is not None and service.browsers.window_closed(task_id)


async def hand_back_what_no_window_shows(service: ScreenService) -> None:
    await service.browsers.close_left_over()
    for task_id in service.browsers.held_by_the_user_on_disk():
        control = service.browsers.control(task_id)
        control.hand_back_if_unchanged(control.epoch)
        service.site_holds.hand_back(task_id)


SHOWN_ON_THE_SCREEN = "This cloud computer is shown on the Screen in the app."
KEEPS_WHAT_ATLAS_TYPED = (
    "Atlas's browser can't be shown yet: its page holds something Atlas filled in that's waiting "
    "for you, and opening the window reloads the page. Answer Atlas's card first. Take over "
    "reloads it too: what Atlas filled in is dropped, and you do that step yourself."
)
UNCHECKED_ON_HAND_BACK = (
    "Atlas couldn't check the page before taking the browser back. You still have control; "
    "let the page finish loading, then hand it back again."
)


async def _holds_no_private_field(service: ScreenService, owner: OwnedBrowser) -> None:
    """A declined Hand back (the user's Skip) leaves this check to every later read."""
    try:
        await owner.browser.check_capture()
    except FilledFields:
        raise
    except RepTookOver as refused:
        raise RepTookOver(UNCHECKED_ON_HAND_BACK) from refused
    if owner.display is not None:
        await service.computer.verify_surface(owner.display)
