"""Authenticated, execution-fenced feed reads allocate no browser or authenticated site state."""

from fastapi import FastAPI, HTTPException

from cloud_computer.contracts import FeedPage, FeedReadRequest
from cloud_computer.feed_network import FeedNetwork
from cloud_computer.feed_reader import ERRORS, read
from cloud_computer.leases import Leases


def add_feed_routes(app: FastAPI, leases: Leases, network: FeedNetwork) -> None:
    @app.post("/feeds/read")
    async def public_feed(request: FeedReadRequest) -> FeedPage:
        leases.validate(request.task_id, request.epoch)
        try:
            result = await read(
                request, network, lambda: leases.validate(request.task_id, request.epoch)
            )
        except ERRORS:
            raise HTTPException(
                status_code=422,
                detail="Feed unavailable: check its public HTTPS URL, DNS, size or XML format.",
            ) from None
        leases.validate(request.task_id, request.epoch)
        return result
