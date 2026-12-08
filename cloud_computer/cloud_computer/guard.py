"""The HTTP guard every request passes: the cloud computer's key, the user's clock, on the user's
own computer only the browser's routes, then what the request's route (`routes.ROUTES`)
declares: sleep, use, its task's lease, the task's browser, the session's turn, the browser's
control, a site the user holds and LinkedIn's pace. A route the table doesn't declare reaches no
guard and no handler, only FastAPI's 404 or 405."""

import json
from collections.abc import Awaitable, Callable
from contextlib import nullcontext, suppress
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from cloud_computer import keys
from cloud_computer.activity import SleepHeld
from cloud_computer.browser import BrowserRefusal
from cloud_computer.browser_errors import TOOK_OVER, FilledFields
from cloud_computer.contracts import (
    Asker,
    Busy,
    FilledFieldsRefusal,
    NavigateRequest,
    Refusal,
)
from cloud_computer.idle_sleep_routes import held_revocation
from cloud_computer.linkedin import DayIsFull, LinkedInPace, NotForThisRun
from cloud_computer.machine_recovery import Recovery
from cloud_computer.rep_clock import HEADER as REP_ZONE
from cloud_computer.routes import ROUTES, Route
from cloud_computer.screen import ControlHeld
from cloud_computer.service import Service
from cloud_computer.this_computer import NOT_THE_BROWSERS, ONLY_BROWSES
from cloud_computer.turns import NotYourTurn

REFUSED = "This cloud computer answers only its own profile."
BUSY = "Another of Atlas's sessions is using the cloud computer's browser."
REP_HAS_CONTROL = (
    "The rep has control of the cloud computer: wait until they hand it back."  # allow-word: rep
)
USER_HAS_ATLAS_BROWSER = (
    "The user has taken over Atlas's browser, which is open in its own window on their computer, "
    "so Atlas can't use it now. Tell them to press Hand back in Atlas's browser pane when "
    "they're done there, and wait for that before using the browser again."
)

USER_TOOK_ATLAS_BROWSER = (
    "The user took over Atlas's browser while Atlas was acting, so Atlas dropped what it was "
    "doing. Tell them to press Hand back in Atlas's browser pane when they're done there, and "
    "read the page again once they have."
)


def refusal_while_the_user_holds(service: Service) -> str:
    return USER_HAS_ATLAS_BROWSER if service.this_computer else REP_HAS_CONTROL


def took_over_while_acting(service: Service) -> str:
    return USER_TOOK_ATLAS_BROWSER if service.this_computer else TOOK_OVER


type Next = Callable[[Request], Awaitable[Response]]


class Body:
    """A request's body, read once and parsed at most once, however many steps read it."""

    def __init__(self, raw: bytes) -> None:
        self.raw = raw
        self._named: Any = None
        self._parsed = False

    def named(self) -> Any:
        """The body's JSON (`{}` when empty); raises ValueError when it isn't JSON."""
        if not self._parsed:
            self._named = json.loads(self.raw or b"{}")
            self._parsed = True
        return self._named


def add_guard(app: FastAPI, service: Service, key_hash: str, recovery: Recovery) -> None:
    @app.middleware("http")
    async def guard(request: Request, call_next: Next) -> Response:
        if not keys.matches(request.headers.get("authorization"), key_hash):
            return JSONResponse(Refusal(error=REFUSED).model_dump(), status_code=401)
        service.rep_clock.heard(request.headers.get(REP_ZONE))
        if service.this_computer and request.url.path.startswith(NOT_THE_BROWSERS):
            return JSONResponse(Refusal(error=ONLY_BROWSES).model_dump(), status_code=403)
        route = ROUTES.get(request.url.path)
        if route is None or request.method != route.method:
            return await call_next(request)
        body = Body(await request.body())
        return await _while_awake(service, route, body, request, call_next, recovery)


async def _while_awake(
    service: Service,
    route: Route,
    body: Body,
    request: Request,
    call_next: Next,
    recovery: Recovery,
) -> Response:
    if service.activity.sleeping and route.asleep == "revoked":
        return await held_revocation(request, service, recovery)
    if route.asleep == "served":
        return await _under_its_lease(service, route, body, request, call_next)
    try:
        if service.activity.sleeping:
            raise SleepHeld
        if _leaves_idle(route, body):
            return await _under_its_lease(service, route, body, request, call_next)
        with service.activity.in_use():
            return await _under_its_lease(service, route, body, request, call_next)
    except SleepHeld:
        return JSONResponse(
            Refusal(
                error="The cloud computer is going to sleep; wake it before working."
            ).model_dump(),
            status_code=503,
            headers={"Atlas-Machine-State": "sleeping"},
        )


def _leaves_idle(route: Route, body: Body) -> bool:
    if route.passive == "unless_waking":
        with suppress(ValueError, AttributeError):
            return body.named().get("wake") is False
        return False
    return route.passive == "always"


async def _under_its_lease(
    service: Service, route: Route, body: Body, request: Request, call_next: Next
) -> Response:
    task_id: str | None = None
    if route.lease != "none":
        try:
            named = body.named()
            if route.checked_first and route.request is not None:
                route.request.model_validate(named)
            leases = service.browsers.leases
            if route.lease in ("parked", "parked_send"):
                leases.validate_parked(named.get("task_id"), sending=route.lease == "parked_send")
            elif route.lease == "retained":
                leases.validate_retained(named.get("task_id"), named.get("epoch"))
            elif route.lease == "artifact":
                leases.validate_artifact(named.get("task_id"), named.get("epoch"))
            else:
                leases.validate(
                    named.get("task_id"), named.get("epoch"), browser=route.surface == "browser"
                )
        except (ValueError, TypeError, AttributeError):
            return JSONResponse({"error": "Invalid request."}, status_code=422)
        except BrowserRefusal as error:
            return JSONResponse({"error": str(error)}, status_code=error.status)
        task_id = named.get("task_id")
    holds = service.workspaces.holds
    if route.writes_files:
        await service.refresh_file_holds()
    with holds.using(task_id) if holds is not None else nullcontext():
        return await _on_its_browser(service, route, body, request, call_next)


async def _on_its_browser(
    service: Service, route: Route, body: Body, request: Request, call_next: Next
) -> Response:
    if route.surface == "none" or (route.surface == "display" and service.this_computer):
        return await call_next(request)
    try:
        named = body.named()
        task_id = named.get("task_id")
    except (ValueError, TypeError, AttributeError):
        return JSONResponse({"error": "Invalid request."}, status_code=422)
    if task_id is not None and (not isinstance(task_id, str) or not 0 < len(task_id) <= 128):
        return JSONResponse({"error": "Invalid task identity."}, status_code=422)
    passive = _leaves_idle(route, body)
    try:
        async with service.browsers.select(
            task_id,
            create=not passive,
            restore_browser=route.restores_browser,
            downloads=service.workspaces.downloads()
            if named.get("folder") is not None
            or (task_id is not None and service.workspaces.last_task_folder(task_id) is not None)
            else None,
            session_id=asking if isinstance(asking := named.get("session_id"), str) else None,
        ) as owned:
            if isinstance(named.get("session_id"), str):
                owned.session_id = named["session_id"]
            if passive:
                return await call_next(request)
            response = await _in_its_turn(
                service,
                route,
                body,
                request,
                lambda req: _controlled(service, route, body, req, call_next),
            )
            if route.saves_sign_ins:
                await owned.browser.save_sign_ins()
            return response
    except BrowserRefusal as error:
        if error.status == 423:
            return JSONResponse(Busy(error=str(error)).model_dump(), status_code=423)
        return JSONResponse(refusal_of(error).model_dump(), status_code=error.status)


async def _controlled(
    service: Service, route: Route, body: Body, request: Request, call_next: Next
) -> Response:
    if route.control == "none":
        return await call_next(request)
    approved_send = route.lease == "parked_send"
    try:
        async with service.control.automation() as epoch, service.browsers.current.mutex:
            named = body.named()
            if approved_send:
                service.browsers.leases.validate_parked(named.get("task_id"), sending=True)
            else:
                service.browsers.leases.validate(
                    named.get("task_id"), named.get("epoch"), browser=True
                )
            fence = service.browsers.leases.fence(service.browsers.current.task_id)
            on_the_site = (
                service.site_holds.writer(
                    await _lands_on(service, route, body), service.browsers.live_page_url
                )
                if route.control == "acts"
                else nullcontext()
            )
            async with on_the_site:
                response = await call_next(request)
            if approved_send:
                return response
            if service.browsers.leases.fence(service.browsers.current.task_id) != fence:
                return JSONResponse(
                    {
                        "error": "The task execution owner changed; "
                        "its action outcome may be uncertain."
                    },
                    status_code=503,
                )
            if service.control.epoch != epoch:
                return JSONResponse({"error": took_over_while_acting(service)}, status_code=409)
            return response
    except ControlHeld:
        if approved_send:
            return JSONResponse(
                Busy(error=refusal_while_the_user_holds(service)).model_dump(), status_code=423
            )
        return JSONResponse(
            Refusal(error=refusal_while_the_user_holds(service)).model_dump(), status_code=409
        )


async def _lands_on(service: Service, route: Route, body: Body) -> str:
    if route.lands == "target":
        return _target_url(body.raw)
    if route.lands == "move":
        action = body.named().get("action", "back")
        return await service.browser.landing_url(str(action))
    return service.browser.page_url


async def _in_its_turn(
    service: Service, route: Route, body: Body, request: Request, call_next: Next
) -> Response:
    if not route.takes_turn:
        return await call_next(request)
    if _user_holds(service):
        return JSONResponse(
            Refusal(error=refusal_while_the_user_holds(service)).model_dump(), status_code=409
        )
    try:
        asker = Asker.model_validate_json(body.raw)
    except ValidationError:
        return JSONResponse({"error": "Invalid request."}, status_code=422)
    service.workspaces.asked_in(asker.task_id, asker.folder)
    try:
        await service.turns.take(asker.session_id, asker.trigger)
    except NotYourTurn:
        return JSONResponse(Busy(error=BUSY).model_dump(), status_code=423)
    if _user_holds(service):
        return JSONResponse(
            Refusal(error=refusal_while_the_user_holds(service)).model_dump(), status_code=409
        )
    if route.linkedin != "none":
        target = _target_url(body.raw) if route.lands == "target" else service.browser.page_url
        if service.linkedin.covers(target):
            refused = await _linkedin_refusal(service.linkedin, asker.trigger, route)
            if refused is not None:
                return refused
    return await call_next(request)


def refusal_of(error: BrowserRefusal) -> Refusal:
    """How a browser refusal is answered: a page holding filled private fields marked apart."""
    if isinstance(error, FilledFields):
        return FilledFieldsRefusal(error=str(error))
    return Refusal(error=str(error))


def _user_holds(service: Service) -> bool:
    return service.control.holder == "rep"  # allow-word: rep


def _target_url(body: bytes) -> str:
    try:
        return NavigateRequest.model_validate_json(body).url
    except ValidationError:
        return ""


async def _linkedin_refusal(linkedin: LinkedInPace, trigger: str, route: Route) -> Response | None:
    try:
        await linkedin.before(trigger=trigger, opens_a_page=route.linkedin == "opens_a_page")
    except NotForThisRun:
        error = "Atlas opens LinkedIn only when the rep asks for it in chat."  # allow-word: rep
        return JSONResponse(Refusal(error=error).model_dump(), status_code=403)
    except DayIsFull:
        error = (
            f"Atlas has opened {linkedin.daily_pages} LinkedIn pages today, as many as it opens "
            "in a day, so LinkedIn has no reason to restrict "
            "the rep's account. Ask again tomorrow."  # allow-word: rep
        )
        return JSONResponse(Refusal(error=error).model_dump(), status_code=429)
    return None
