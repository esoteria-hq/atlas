"""Authenticated browser pixel routes on the currently selected task browser."""

from fastapi import FastAPI

from cloud_computer.browsers import Browsers
from cloud_computer.contracts import (
    BrowserCrop,
    BrowserCropRequest,
    BrowserEvidence,
    BrowserGestureRequest,
    BrowserObservation,
    BrowserObserveRequest,
    BrowserPixelRequest,
    Page,
)


def add_browser_pixel_routes(app: FastAPI, browsers: Browsers) -> None:
    @app.post("/browser/observe")
    async def observe_browser(request: BrowserObserveRequest) -> BrowserObservation:
        return await browsers.current.browser.pixels.observe(browsers.leases.fence(request.task_id))

    @app.post("/browser/crop")
    async def crop_browser(request: BrowserCropRequest) -> BrowserCrop:
        return await browsers.current.browser.pixels.crop(
            request.observation_id, request.crop, browsers.leases.fence(request.task_id)
        )

    @app.post("/browser/pixel-evidence")
    async def pixel_evidence(request: BrowserPixelRequest) -> BrowserEvidence:
        result = await browsers.current.browser.pixels.evidence(
            request.observation_id,
            request.x,
            request.y,
            browsers.leases.fence(request.task_id),
            mode=request.mode,
            modifiers=request.modifiers,
            hold_ms=request.hold_ms,
        )
        return BrowserEvidence.model_validate(result)

    @app.post("/browser/click-pixel")
    async def click_pixel(request: BrowserPixelRequest) -> Page:
        return await browsers.current.browser.visual.click(
            request,
            browsers.leases.fence(request.task_id),
            lambda: browsers.leases.validate(request.task_id, request.epoch, browser=True),
        )

    @app.post("/browser/gesture-evidence")
    async def gesture_evidence(request: BrowserGestureRequest) -> BrowserEvidence:
        return BrowserEvidence.model_validate(
            await browsers.current.browser.gesture_evidence(
                request, browsers.leases.fence(request.task_id)
            )
        )

    @app.post("/browser/drag-pixel")
    async def drag_pixel(request: BrowserGestureRequest) -> Page:
        return await browsers.current.browser.visual.drag(
            request,
            browsers.leases.fence(request.task_id),
            lambda: browsers.leases.validate(request.task_id, request.epoch, browser=True),
        )
