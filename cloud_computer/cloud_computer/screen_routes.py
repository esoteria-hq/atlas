"""Task-owned Screen tickets and private control; teaching is an explicit observer."""

from typing import Protocol

from fastapi import FastAPI, Response, WebSocket
from fastapi.responses import JSONResponse

from cloud_computer import keys
from cloud_computer.activity import Activity
from cloud_computer.browser import BrowserRefusal
from cloud_computer.browsers import Browsers
from cloud_computer.computer import Computer
from cloud_computer.contracts import (
    ControlState,
    HandBack,
    Refusal,
    ScreenTicket,
    ScreenTicketRequest,
    TaskSelection,
)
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

    @app.post("/screen/ticket")
    async def screen_ticket(request: ScreenTicketRequest | None = None) -> Response:
        if service.browsers.current.screen_socket is None:
            refusal = Refusal(error="This cloud computer has no screen to show.")
            return JSONResponse(refusal.model_dump(), status_code=503)
        return JSONResponse(
            ScreenTicket(ticket=tickets.issue(service.browsers.current.task_id)).model_dump()
        )

    @app.websocket("/screen")
    async def screen(viewer: WebSocket) -> None:
        """The virtual screen, for a viewer with the key and an unused ticket; view-only."""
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

    @app.get("/screen/control")
    def screen_control(task_id: str | None = None) -> ControlState:
        control = service.browsers.control(task_id)
        return ControlState(holder=control.holder, epoch=control.epoch)

    @app.post("/screen/take-over")
    async def take_over(request: TaskSelection | None = None) -> ControlState:
        """The user takes the mouse and keyboard: their input reaches the screen, Atlas waits.
        On the user's own computer, the task's Chrome is shown to them in a window instead."""
        task_id = request.task_id if request else None
        control = service.browsers.control(task_id)
        if service.this_computer:
            service.this_computer.check_screen()
        # Once the site is held for the user, this task's own input under way (a long typing
        # run, a script) stops at its next check rather than finish first: the hold then waits
        # for the inputs already begun there. A refused hold interrupts nothing.
        hold = await service.site_holds.take_over(
            task_id, service.browsers.page_url(task_id), held=control.interrupt
        )
        try:
            await service.teaching.stop_task(task_id, "Private Take over stopped teaching.")
            await control.take_over_safely()
            await _shown_to_the_user(service, task_id, control)
        except BaseException:
            # The user never got the screen, so Atlas isn't kept off the site for them.
            service.site_holds.release(hold)
            raise
        await service.browsers.suspend_dialogs(task_id)
        service.browsers.handed_over(task_id)
        if session_id := service.browsers.session_id(task_id):
            await service.terminal.stop_apps(session_id)
        return ControlState(holder=control.holder, epoch=control.epoch)

    @app.post("/screen/hand-back")
    async def hand_back(request: HandBack | None = None) -> ControlState:
        control = service.browsers.control(request.task_id if request else None)
        task_id = request.task_id if request else None
        # What the rep opened from the dock closes, as Atlas's apps did at Take over.
        if session_id := service.browsers.session_id(task_id):
            await service.terminal.stop_apps(session_id)
        await _kept_from_the_user(service, task_id, checked=not (request and request.declined))
        # On the user's own computer its window closes before Atlas may use it again.
        await service.browsers.hide(task_id)
        await control.hand_back_safely()
        service.site_holds.hand_back(task_id)
        return ControlState(holder=control.holder, epoch=control.epoch)


async def _shown_to_the_user(service: ScreenService, task_id: str | None, control: Control) -> None:
    """On the user's own computer, the task's Chrome in a window for the user who took it over;
    when it can't be shown, control goes back to Atlas."""
    try:
        await service.browsers.show(task_id)
    except BaseException:
        await control.hand_back_safely()
        raise


async def _kept_from_the_user(
    service: ScreenService, task_id: str | None, *, checked: bool
) -> None:
    """What the user did on the task's browser while they held it, kept as Atlas takes it back:
    their sign-ins and password managers. `checked`: the page is first checked to hold no filled
    private field, which a declined Hand back (the user's Skip) leaves to every later read.
    On the user's own computer, a window the user closed left no page to check or read: its
    sign-ins were written back as they changed (`Browsers.keep_saving_sign_ins`)."""
    async with service.browsers.select(task_id) as owner, owner.mutex:
        if service.this_computer and not owner.browser.running:
            return
        if checked:
            await owner.browser.check_capture()
            if owner.display is not None:
                await service.computer.verify_surface(owner.display)
        # A sign-in the user just made serves every later task from now on.
        await owner.browser.save_sign_ins()
        # So does a password manager they signed in to.
        await owner.browser.managers.save(theirs=True)
