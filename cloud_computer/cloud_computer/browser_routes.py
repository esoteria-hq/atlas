"""Task-owned browser HTTP routes; guards and turn admission stay in the app middleware."""

import asyncio

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from cloud_computer.browser import NotAllowed
from cloud_computer.browser_downloads import retained_status
from cloud_computer.browser_pixel_routes import add_browser_pixel_routes
from cloud_computer.contracts import (
    BrowserDiagnostics,
    BrowserEvidence,
    BrowserRequest,
    ClickRequest,
    DialogEvidenceRequest,
    DialogRequest,
    Downloads,
    DragRequest,
    ElementRequest,
    EvidenceRequest,
    FillAndPayRequest,
    FindRequest,
    Found,
    HistoryRequest,
    NavigateRequest,
    Page,
    PageText,
    Picture,
    PictureRequest,
    PressRequest,
    PrivateFillRequest,
    PrivatePreflight,
    PrivatePreflightRequest,
    ReadRequest,
    RegionCatalog,
    RegionDiscoverRequest,
    RegionRead,
    RegionReadRequest,
    Released,
    ResourceRequest,
    RunCodeAnswer,
    RunCodeRequest,
    ScrollRequest,
    SearchRequest,
    SelectRequest,
    SessionRequest,
    SnapshotRequest,
    Tabs,
    TabsRequest,
    TypeRequest,
    UploadRequest,
    WaitRequest,
)
from cloud_computer.service import Service


def add_browser_routes(app: FastAPI, service: Service) -> None:
    """Register browser routes behind the application's task, control and execution guards."""
    add_browser_pixel_routes(app, service.browsers)
    _read_routes(app, service)
    _action_routes(app, service)
    _tab_routes(app, service)
    _dialog_routes(app, service)


def _read_routes(app: FastAPI, service: Service) -> None:
    @app.post("/downloads/status")
    async def download_status(request: SessionRequest) -> Downloads:
        path = service.workspaces.task_root(request.task_id) / "browser-downloads.json"
        return await asyncio.to_thread(retained_status, path)

    @app.post("/browser/evidence")
    async def evidence(request: EvidenceRequest) -> BrowserEvidence:
        return BrowserEvidence.model_validate(
            await service.browser.evidence(
                request.ref, target=request.target, key=request.key, text=request.text
            )
        )

    @app.post("/browser/resource-evidence")
    async def resource_evidence(request: ResourceRequest) -> BrowserEvidence:
        return BrowserEvidence.model_validate(await service.browser.resources.evidence(request))

    @app.post("/browser/fetch-file")
    async def fetch_resource(request: ResourceRequest) -> Page:
        return await service.browser.resources.fetch(
            request, lambda: service.browsers.leases.validate(request.task_id, request.epoch)
        )

    @app.post("/browser/diagnostics")
    async def diagnostics(request: SessionRequest) -> BrowserDiagnostics:
        return await service.browser.diagnostics.read()

    @app.post("/browser/regions")
    async def regions(request: RegionDiscoverRequest) -> RegionCatalog:
        return await service.browser.regions.discover(request)

    @app.post("/browser/read-region")
    async def read_region(request: RegionReadRequest) -> RegionRead:
        return await service.browser.regions.read(request)

    @app.post("/browser/wait")
    async def wait(request: WaitRequest) -> Page:
        return await service.browser.wait(request.text, request.ref, request.state, request.timeout)

    @app.post("/browser/snapshot")
    async def snapshot(request: SnapshotRequest) -> Page:
        return await service.browser.snapshot()

    @app.post("/browser/picture")
    async def picture(request: PictureRequest) -> Picture:
        return await service.browser.picture(numbered=request.numbered)

    @app.post("/browser/search")
    async def search(request: SearchRequest) -> Found:
        return Found(
            text=await service.browser.search(
                request.pattern,
                regex=request.regex,
                case_sensitive=request.case_sensitive,
                scope=request.scope,
                most=request.most,
            )
        )

    @app.post("/browser/find")
    async def find(request: FindRequest) -> Found:
        return Found(
            text=await service.browser.find(request.selector, request.attributes, request.most)
        )

    @app.post("/browser/options")
    async def options(request: ElementRequest) -> Found:
        return Found(text=await service.browser.options(request.ref))

    @app.post("/browser/read")
    async def read(request: ReadRequest) -> PageText:
        return await service.browser.read(request.start)


def _action_routes(app: FastAPI, service: Service) -> None:
    @app.post("/browser/navigate")
    async def navigate(request: NavigateRequest) -> Page:
        return await service.browser.navigate(request.url, new_tab=request.new_tab)

    @app.post("/browser/click")
    async def click(request: ClickRequest) -> Page:
        return await service.browser.click(
            request.ref,
            request.expected_evidence,
            mode=request.mode,
            modifiers=request.modifiers,
            checked=request.checked,
            hold_ms=request.hold_ms,
        )

    @app.post("/browser/drag")
    async def drag(request: DragRequest) -> Page:
        return await service.browser.drag(request.ref, request.target, request.expected_evidence)

    @app.post("/browser/type")
    async def type_(request: TypeRequest) -> Page:
        return await service.browser.type(
            request.ref, request.text, request.expected_evidence, append=request.append
        )

    @app.post("/browser/select")
    async def select(request: SelectRequest) -> Page:
        return await service.browser.select(
            request.ref, request.option, request.expected_evidence, options=request.options
        )

    @app.post("/browser/press")
    async def press(request: PressRequest) -> Page:
        return await service.browser.press(request.key, request.expected_evidence)

    @app.post("/browser/run-code")
    async def run_code(request: RunCodeRequest) -> RunCodeAnswer:
        return await service.browser.run_code(request.code)

    @app.post("/browser/scroll")
    async def scroll(request: ScrollRequest) -> Page:
        return await service.browser.scroll(
            request.direction, request.pages, request.ref, request.to_text
        )

    @app.post("/browser/back")
    async def back(request: BrowserRequest) -> Page:
        return await service.browser.history("back")

    @app.post("/browser/history")
    async def history(request: HistoryRequest) -> Page:
        return await service.browser.history(request.action)

    @app.post("/browser/upload")
    async def upload(request: UploadRequest) -> Page:
        return await service.browser.upload(
            request.ref,
            request.path,
            paths=request.paths,
            files=service.workspaces.files(request.task_id, request.folder),
            expected=request.expected_evidence,
        )

    @app.post("/browser/fill-and-pay")
    async def fill_and_pay(request: Request) -> Response:
        """Read by hand: a refused body is answered by where it's wrong, never with what it
        held, as FastAPI's own answer would (it repeats the card)."""
        try:
            asked = FillAndPayRequest.model_validate_json(await request.body())
        except ValidationError as error:
            wrong = sorted({".".join(map(str, each["loc"])) for each in error.errors()})
            return JSONResponse({"error": f"Invalid checkout request: {', '.join(wrong)}."}, 422)
        paid = await service.browser.private.fill_and_pay(
            asked.ref, asked.expected_evidence, asked.card
        )
        return JSONResponse(paid.model_dump())

    @app.post("/browser/fill-private")
    async def fill_private(request: Request) -> Response:
        """Read by hand, as fill-and-pay is: a refused body is answered by where it's wrong,
        never with the values it held."""
        try:
            asked = PrivateFillRequest.model_validate_json(await request.body())
        except ValidationError as error:
            wrong = sorted({".".join(map(str, each["loc"])) for each in error.errors()})
            return JSONResponse({"error": f"Invalid fill request: {', '.join(wrong)}."}, 422)
        filled = await service.browser.private.fill(asked)
        service.browsers.form_answered()
        return JSONResponse(filled.model_dump())

    @app.post("/browser/fill-private/preflight")
    async def preflight_private(request: PrivatePreflightRequest) -> PrivatePreflight:
        checked = await service.browser.private.preflight(request)
        if all(field.status == "reachable" for field in checked.fields):
            service.browsers.form_asked()
        return checked


def _tab_routes(app: FastAPI, service: Service) -> None:
    @app.post("/browser/release")
    async def release_browser(request: BrowserRequest) -> Released:
        await service.turns.release(request.session_id)
        service.browsers.leases.release(request.task_id)
        service.workspaces.end_holds(request.task_id)
        return Released()

    @app.post("/browser/tabs")
    async def tabs(request: TabsRequest) -> Tabs:
        if request.action == "list":
            return Tabs(tabs=await service.browser.tabs())
        if request.tab is None:
            raise NotAllowed(f"Say which tab to {request.action}, by its number.")
        if request.action == "switch":
            page = await service.browser.switch_tab(request.tab)
            return Tabs(tabs=await service.browser.tabs(), page=page)
        return Tabs(tabs=await service.browser.close_tab(request.tab))


def _dialog_routes(app: FastAPI, service: Service) -> None:
    @app.post("/browser/dialog-evidence")
    async def dialog_evidence(request: DialogEvidenceRequest) -> BrowserEvidence:
        return BrowserEvidence.model_validate(
            await service.browser.dialog_evidence(request.dialog_id)
        )

    @app.post("/browser/dialog")
    async def dialog(request: DialogRequest) -> Page:
        return await service.browser.dialog(
            request.dialog_id, request.accept, request.expected_evidence
        )
