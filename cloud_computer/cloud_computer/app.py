"""The service's API: the browser actions, parked pages, Screen, terminal and files the user's
profile asks for, a Mac's tunnel, and what the machine broker asks, all refused without the cloud
computer's key."""

import asyncio
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.gzip import GZipMiddleware

from cloud_computer.activity import Activity
from cloud_computer.answer_hiding import hide_held_fills
from cloud_computer.browser import BrowserRefusal, NotAllowed
from cloud_computer.browser_downloads import recover_downloads
from cloud_computer.browser_errors import TOOK_OVER, BrowserSurface
from cloud_computer.browser_proxy import BrowserProxy
from cloud_computer.browser_routes import add_browser_routes
from cloud_computer.browsers import Browsers
from cloud_computer.browsing_place import CloudExit
from cloud_computer.capability_routes import add_computer_routes, add_file_routes
from cloud_computer.capture_routes import add_capture_routes
from cloud_computer.captures import Captures
from cloud_computer.chrome import drop_all_caches
from cloud_computer.coding_agents import CodingAgents, CodingSetup
from cloud_computer.coding_routes import add_coding_routes
from cloud_computer.computer import Computer
from cloud_computer.contracts import (
    ActivityAnswer,
    BrowserSurfaceRefusal,
    Busy,
    ChallengeCounts,
    Command,
    CommandStatusRequest,
    FileInfo,
    FileRequest,
    ManagedCommand,
    ManagedRunRequest,
    NameTakenRefusal,
    Parked,
    ParkedRequest,
    ParkRequest,
    Refusal,
    Released,
    RunRequest,
    SendParkedRequest,
    TaskClaimRequest,
    TaskHeartbeatRequest,
    TaskHeartbeatResult,
    TerminalStopRequest,
)
from cloud_computer.dock import DockApp, front_chrome
from cloud_computer.feed_network import FeedNetwork
from cloud_computer.feed_routes import add_feed_routes
from cloud_computer.file_holds import FileHolds
from cloud_computer.files import FileRefusal, NameTaken
from cloud_computer.guard import (
    BUSY,
    add_guard,
    refusal_of,
    refusal_while_the_user_holds,
    took_over_while_acting,
)
from cloud_computer.gzip_requests import AcceptGzipRequests, CoalesceSmallResponses
from cloud_computer.idle_closing import ON_THIS_COMPUTER, IdleClosing
from cloud_computer.idle_sleep_routes import add_idle_sleep_routes
from cloud_computer.linkedin import LinkedInPace
from cloud_computer.machine_recovery import Recovery
from cloud_computer.password_manager_routes import add_password_manager_routes
from cloud_computer.release_version import NamesItsVersion
from cloud_computer.rep_clock import RepClock
from cloud_computer.rep_launch import open_for_rep
from cloud_computer.repository_routes import add_repository_routes
from cloud_computer.screen import ControlHeld, Tickets
from cloud_computer.screen_routes import add_screen_routes, hand_back_what_no_window_shows
from cloud_computer.service import Service as _Service
from cloud_computer.site_holds import SiteHolds
from cloud_computer.storage import Storage
from cloud_computer.storage_routes import add_storage_routes
from cloud_computer.teaching import Teaching
from cloud_computer.teaching_routes import add_teaching_routes
from cloud_computer.terminal import LocalTerminal, RunnerTerminal, Terminal
from cloud_computer.this_computer import ThisComputer
from cloud_computer.tunnel_routes import add_tunnel_routes
from cloud_computer.turns import NotYourTurn
from cloud_computer.web_bot_auth import Signer
from cloud_computer.workload_control import ENABLED, SocketControl, WorkloadControl
from cloud_computer.workspaces import Workspaces


def create_app(
    *,
    data_dir: Path,
    key_hash: str,
    headless: bool = False,
    chrome: Path | None = None,
    give_up_after: float = 25.0,
    wait_for_turn: float = 20.0,
    holder_quiet_after: float = 120.0,
    linkedin_hosts: tuple[str, ...] = ("linkedin.com",),
    linkedin_pace: tuple[float, float] = (8.0, 20.0),
    linkedin_daily_pages: int = 80,
    terminal_socket: Path | None = None,
    screen_socket: Path | None = None,
    ticket_life: float = 30.0,
    parked_for: float = 7200.0,
    release: str = "development",
    browser_limit: int = 4,
    freeze_after: float = 30.0,
    desktop: Path | None = None,
    feed_network: FeedNetwork | None = None,
    workload_control: WorkloadControl | None = None,
    browser_proxy: BrowserProxy | None = None,
    idle_closing: IdleClosing | None = None,
    clock: Callable[[], float] | None = None,
    signer: Signer | None = None,
    cloud_exit: CloudExit | None = None,
    coding: CodingSetup | None = None,
    this_computer: ThisComputer | None = None,
) -> FastAPI:
    """Serve lazily allocated task-owned browsers, displays, files and commands.

    Every route requires the profile key. Unset, `browser_proxy` is the Cloud route's and `clock`
    the event loop's. With `this_computer`, browser only, idle by ON_THIS_COMPUTER.
    """
    rep_clock = RepClock()
    proxy = browser_proxy or (this_computer.proxy() if this_computer else BrowserProxy())
    browsers = Browsers(
        data_dir,
        proxy=proxy,
        headless=headless,
        this_computer=this_computer,
        chrome=chrome,
        give_up_after=give_up_after,
        wait_for_turn=wait_for_turn,
        holder_quiet_after=holder_quiet_after,
        parked_for=parked_for,
        limit=browser_limit,
        screen_socket=screen_socket,
        desktop=desktop,
        rep_clock=rep_clock,
        freeze_after=freeze_after,
        idle_closing=idle_closing or (ON_THIS_COMPUTER if this_computer else IdleClosing()),
        clock=clock,
        signer=signer,
        cloud_exit=cloud_exit,
    )
    storage = Storage(data_dir)
    computer = Computer()
    workspaces = _workspaces(data_dir, browsers, clock, idle_closing)
    captures = Captures(data_dir, browsers, computer, workspaces)
    recovery = Recovery(data_dir, workload_control or _workload_control(), release)
    service = _Service(
        recovery=recovery,
        computer=computer,
        captures=captures,
        teaching=Teaching(data_dir, browsers, workspaces.home),
        site_holds=SiteHolds(data_dir),
        browsers=browsers,
        workspaces=workspaces,
        activity=Activity(sleep_file=data_dir / "idle-sleep"),
        tickets=Tickets(life=ticket_life),
        terminal=_terminal(data_dir, terminal_socket, rep_clock),
        linkedin=LinkedInPace(
            data_dir, hosts=linkedin_hosts, pace=linkedin_pace, daily_pages=linkedin_daily_pages
        ),
        rep_clock=rep_clock,
        this_computer=this_computer,
    )

    _tell_browsers(service)
    jobs = (coding or CodingSetup()).agents(service.terminal, workspaces, data_dir)

    app = FastAPI(title="Atlas cloud computer", lifespan=_lifespans(service, data_dir, jobs))
    add_guard(app, service, key_hash, recovery)
    app.add_middleware(NamesItsVersion)
    hide_held_fills(app, service.browsers.held_fill_values)
    app.add_middleware(CoalesceSmallResponses, minimum_size=500)
    app.add_middleware(GZipMiddleware, minimum_size=500, compresslevel=6)
    app.add_middleware(AcceptGzipRequests)

    _error_handlers(app, service)
    _add_routes(app, service, storage, feed_network or FeedNetwork(), key_hash, release)
    add_tunnel_routes(app, proxy, key_hash, allow_tunnel=this_computer is None)
    add_coding_routes(app, jobs)
    return app


def _terminal(
    data_dir: Path, terminal_socket: Path | None, rep_clock: RepClock
) -> RunnerTerminal | LocalTerminal:
    if terminal_socket:
        return RunnerTerminal(terminal_socket, rep_clock=rep_clock)
    return LocalTerminal(data_dir / "work", rep_clock=rep_clock)


def _tell_browsers(service: _Service) -> None:
    browsers, captures = service.browsers, service.captures
    browsers.launcher = lambda task_id, chosen: _launch_from_dock(service, task_id, chosen)
    browsers.may_freeze = lambda: not (captures.active or service.teaching.active)

    async def in_use(task_id: str) -> bool:
        recording = captures.active or service.teaching.active
        return (
            recording
            or browsers.downloading(task_id)
            or await service.terminal.task_active(task_id)
        )

    browsers.in_use = in_use


def _add_routes(
    app: FastAPI,
    service: _Service,
    storage: Storage,
    feed_network: FeedNetwork,
    key_hash: str,
    release: str,
) -> None:
    add_computer_routes(app, service.browsers, service.terminal, service.computer)
    add_browser_routes(app, service)
    add_password_manager_routes(app, service)
    add_file_routes(app, service.workspaces, storage)
    add_feed_routes(app, service.browsers.leases, feed_network)
    add_storage_routes(app, storage)
    add_capture_routes(app, service.captures)
    add_teaching_routes(app, service.teaching)
    add_repository_routes(app, service.terminal)
    _parked_routes(app, service)
    add_screen_routes(app, service, key_hash)
    _machine_routes(app, service, release)
    add_idle_sleep_routes(app, service, service.recovery)


def _workspaces(
    data_dir: Path,
    browsers: Browsers,
    clock: Callable[[], float] | None,
    idle_closing: IdleClosing | None,
) -> Workspaces:
    holds = FileHolds(
        browsers.leases.active, clock or time.monotonic, (idle_closing or IdleClosing()).after
    )
    return Workspaces(data_dir, holds)


def _lifespans(
    service: _Service, data_dir: Path, coding: CodingAgents
) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    return lambda _: _lifespan(service, data_dir, coding)


@asynccontextmanager
async def _lifespan(
    service: _Service, data_dir: Path, coding: CodingAgents
) -> AsyncGenerator[None]:
    if service.this_computer:
        await hand_back_what_no_window_shows(service)
    await asyncio.to_thread(drop_all_caches, data_dir)
    await asyncio.to_thread(recover_downloads, data_dir)
    await asyncio.to_thread(service.workspaces.empty_trash)
    retrying = _move_left_in_background(service.workspaces)
    proxy = service.browsers.proxy
    if proxy:
        await proxy.start()
    service.browsers.carry_over_old_sign_ins()
    if service.browsers.cloud_exit:
        service.browsers.cloud_exit.start()
    freezer = asyncio.create_task(service.browsers.keep_freezing())
    closer = asyncio.create_task(service.browsers.keep_closing_idle())
    saver = asyncio.create_task(service.browsers.keep_saving_sign_ins_and_forms())
    emptier = asyncio.create_task(_keep_emptying_trash(service.workspaces))
    coding.recover()
    try:
        yield
    finally:
        await coding.aclose()
        freezer.cancel()
        closer.cancel()
        saver.cancel()
        emptier.cancel()
        retrying.cancel()
        await service.browsers.stop_carrying_over()
        await service.teaching.close()
        await service.captures.close()
        await service.terminal.aclose()
        await service.browsers.close()
        if service.browsers.cloud_exit:
            await service.browsers.cloud_exit.close()
        if proxy:
            await proxy.close()


def _move_left_in_background(workspaces: Workspaces) -> asyncio.Task[None]:
    """Carrying a big folder across disks mustn't hold up a wake: never awaited, and a stop leaves
    its thread to finish for the next start to go on from."""
    return asyncio.create_task(asyncio.to_thread(workspaces.move_left))


async def _keep_emptying_trash(workspaces: Workspaces) -> None:
    while True:
        await asyncio.sleep(60 * 60)
        await asyncio.to_thread(workspaces.empty_trash)


def _workload_control() -> WorkloadControl | None:
    return SocketControl() if ENABLED.is_file() else None


async def _launch_from_dock(service: _Service, task_id: str, app: DockApp) -> None:
    browsers = service.browsers
    with service.activity.in_use():
        control = browsers.control(task_id)
        if control.holder != "rep":
            raise NotAllowed("Take over to open apps from the dock.")
        async with browsers.select(task_id, create=False) as owned:
            display = owned.display
            if display is None:
                raise NotAllowed("The dock opens apps on a task's own display.")

            async def front(_: int) -> None:
                await front_chrome(display.environment)

            await open_for_rep(
                app,
                holder=control.holder,
                task_id=task_id,
                session_id=browsers.session_id(task_id) or task_id,
                display=display.number,
                folder=service.workspaces.last_task_folder(task_id),
                terminal=service.terminal,
                front_chrome=front,
            )
            if app != "chrome":
                await service.computer.ready(display, app)


def _error_handlers(app: FastAPI, service: _Service) -> None:
    @app.exception_handler(BrowserRefusal)
    async def refused(_: Request, error: BrowserRefusal) -> Response:
        refusal = (
            BrowserSurfaceRefusal(error=str(error))
            if isinstance(error, BrowserSurface)
            else Refusal(error=took_over_while_acting(service))
            if str(error) == TOOK_OVER
            else refusal_of(error)
        )
        return JSONResponse(refusal.model_dump(), status_code=error.status)

    @app.exception_handler(ControlHeld)
    async def control_held(_: Request, _error: ControlHeld) -> Response:
        return JSONResponse(
            Refusal(error=refusal_while_the_user_holds(service)).model_dump(), status_code=409
        )

    @app.exception_handler(FileRefusal)
    async def file_refused(_: Request, error: FileRefusal) -> Response:
        refusal = NameTakenRefusal if isinstance(error, NameTaken) else Refusal
        return JSONResponse(refusal(error=str(error)).model_dump(), status_code=error.status)


def _parked_routes(app: FastAPI, service: _Service) -> None:

    @app.post("/browser/park")
    async def park(request: ParkRequest) -> Parked:
        at = (request.x, request.y) if request.x is not None and request.y is not None else None
        field, text = request.field, request.text
        typed = (field, text) if field is not None and text is not None else None
        return await service.browser.park(request.ref, at=at, typed=typed)

    @app.post("/parked/send")
    async def send_parked(request: SendParkedRequest) -> Response:
        """The user approved: send the parked page, taking a turn on the browser as a chat run
        would, and waiting while the user has control. A send its run decided at once goes in
        the turn that run holds."""
        if service.control.holder == "rep":
            return JSONResponse(
                Busy(error=refusal_while_the_user_holds(service)).model_dump(), status_code=423
            )
        if request.run is not None and service.turns.holds(request.run):
            return JSONResponse(
                (await service.browser.send_parked(request.parked_id, request.edits)).model_dump()
            )
        asker = f"approval:{request.parked_id}"
        try:
            await service.turns.take(asker, "chat", run=False)
        except NotYourTurn:
            return JSONResponse(Busy(error=BUSY).model_dump(), status_code=423)
        try:
            return JSONResponse(
                (await service.browser.send_parked(request.parked_id, request.edits)).model_dump()
            )
        finally:
            await service.turns.release(asker)

    @app.post("/parked/release")
    async def release_parked(request: ParkedRequest) -> Released:
        await service.browser.release_parked(request.parked_id)
        return Released()

    @app.post("/parked/show")
    async def show_parked(request: ParkedRequest) -> Response:
        """The user will send it themselves: the parked page comes to the front of its browser."""
        if not await service.browser.show_parked(request.parked_id):
            return JSONResponse(
                Refusal(error="That page is gone: it waited too long or was closed.").model_dump(),
                status_code=410,
            )
        return JSONResponse(Released().model_dump())


def _machine_routes(app: FastAPI, service: _Service, release: str) -> None:
    terminal = service.terminal

    @app.post("/machine/quiesce")
    async def quiesce() -> Released:
        await service.teaching.close()
        service.browsers.leases.quiesce()
        await service.captures.close()
        await terminal.quiesce()
        await service.browsers.close()
        return Released()

    @app.post("/tasks/claim")
    def claim(request: TaskClaimRequest) -> Released:
        service.browsers.leases.claim(
            request.task_id, request.epoch, browser_only=request.browser_only
        )
        return Released()

    @app.post("/tasks/heartbeat")
    def heartbeat(request: TaskHeartbeatRequest) -> TaskHeartbeatResult:
        rejected: list[str] = []
        for task in request.tasks:
            try:
                service.browsers.leases.renew(
                    task.task_id, task.epoch, browser_only=task.browser_only
                )
            except BrowserRefusal:
                rejected.append(task.task_id)
        return TaskHeartbeatResult(rejected=rejected)

    @app.post("/tasks/delete")
    async def delete_task(request: TaskClaimRequest) -> Released:
        service.browsers.leases.delete(request.task_id, request.epoch)
        await service.teaching.stop_task(request.task_id, discard=True)
        await service.captures.stop_task(request.task_id)
        await terminal.stop_task(request.task_id)
        await service.browsers.forget(request.task_id)
        await terminal.forget(request.session_id, request.task_id)
        service.workspaces.forget(request.task_id)
        service.site_holds.hand_back(request.task_id)
        service.workspaces.end_holds(request.task_id)
        return Released()

    @app.post("/tasks/stop")
    async def stop_task(request: TaskClaimRequest) -> Released:
        if service.browsers.leases.stop(
            request.task_id, request.epoch, browser_only=request.browser_only
        ):
            await service.teaching.stop_task(request.task_id, "The task stopped.")
            await service.captures.stop_task(request.task_id)
            if not request.browser_only:
                service.workspaces.end_holds(request.task_id)
                await terminal.stop_task(request.task_id)
        return Released()

    @app.post("/terminal/start")
    async def start(request: ManagedRunRequest) -> ManagedCommand:
        return await terminal.start(request)

    @app.post("/terminal/status")
    async def status(request: CommandStatusRequest) -> ManagedCommand:
        return await terminal.status(request)

    @app.post("/terminal/run")
    async def run(request: RunRequest) -> Command:
        return await _run_terminal(terminal, request)

    @app.post("/terminal/stop")
    async def stop(request: TerminalStopRequest) -> Released:
        """The session's run was stopped: kill its running commands, or only `command_id`."""
        await terminal.stop(request.session_id, request.command_id)
        return Released()

    @app.post("/files/info")
    async def file_info(request: FileRequest) -> FileInfo:
        artifact = await asyncio.to_thread(
            service.workspaces.files(request.task_id, request.folder).artifact, request.path
        )
        return FileInfo(name=artifact.name, size=len(artifact.content), digest=artifact.digest)

    @app.post("/files/read")
    async def file_read(request: FileRequest) -> Response:
        artifact = await asyncio.to_thread(
            service.workspaces.files(request.task_id, request.folder).artifact,
            request.path,
            request.expected_digest,
        )
        return Response(artifact.content, media_type="application/octet-stream")

    _monitor_routes(app, service, release)


def _monitor_routes(app: FastAPI, service: _Service, release: str) -> None:

    @app.get("/activity")
    async def activity_now() -> ActivityAnswer:
        """For the machine broker: the release this runs, and how long nothing has used it."""
        if not await service.recovery.healthy(sleeping=service.activity.sleeping):
            raise HTTPException(503, "The trusted workload fence is not ready.")
        held = await service.held()
        return ActivityAnswer(
            release=release,
            idle_for=service.activity.idle_for(held=held),
            sleeping=service.activity.sleeping,
        )

    @app.get("/challenges")
    def challenges() -> ChallengeCounts:
        """The sites that stood in the way, counted per day and kind, for admins."""
        return service.browsers.challenge_counts()


async def _run_terminal(terminal: Terminal, request: RunRequest) -> Command:
    return await terminal.run(
        request.session_id,
        request.command,
        request.timeout,
        request.task_id,
        cli_logins=request.cli_logins,
        folder=request.folder,
        secrets=request.secrets,
        proxy_credentials=[spec.to_credential() for spec in request.proxy_credentials] or None,
        egress_allowlist=request.egress_allowlist,
    )
