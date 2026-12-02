"""Authenticated explicit observation, retained finalization and idempotent raw deletion."""

from fastapi import FastAPI

from cloud_computer.contracts import Released, TeachingCapture, TeachingDelete, TeachingRequest
from cloud_computer.teaching import Teaching


def add_teaching_routes(app: FastAPI, teaching: Teaching) -> None:
    @app.post("/screen/teaching/start")
    async def start(request: TeachingRequest) -> TeachingCapture:
        return await teaching.start(request)

    @app.post("/screen/teaching/status")
    async def status(request: TeachingRequest) -> TeachingCapture:
        return teaching.status(request)

    @app.post("/screen/teaching/finish")
    async def finish(request: TeachingRequest) -> TeachingCapture:
        return await teaching.finish(request)

    @app.post("/screen/teaching/delete")
    async def delete(request: TeachingDelete) -> Released:
        await teaching.delete(request, give_back=request.give_back)
        return Released()
