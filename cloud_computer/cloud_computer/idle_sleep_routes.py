"""Broker-only idle preparation closes admission and saves browsers without revoking Tasks."""

from typing import Protocol

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from cloud_computer.browser_errors import BrowserRefusal
from cloud_computer.contracts import (
    MachineRecovery,
    MachineReleased,
    PrepareSleepRequest,
    RecoveryStatus,
    Released,
    SleepPrepared,
    TaskClaimRequest,
)
from cloud_computer.machine_recovery import Recovery, RecoveryService


class IdleService(RecoveryService, Protocol):
    async def held(self) -> bool: ...


def add_idle_sleep_routes(app: FastAPI, service: IdleService, recovery: Recovery) -> None:
    """Serialize preparation and resume; a failed save keeps admission closed for recovery."""
    lifecycle = recovery.lock

    @app.post("/machine/prepare-sleep", response_model_exclude_defaults=True)
    async def prepare(request: PrepareSleepRequest) -> SleepPrepared:
        async with lifecycle:
            if request.mode == "hibernate" and not recovery.available:
                raise HTTPException(409, "This machine has no verified workload fence.")
            generation = service.activity.generation
            held = await service.held()
            if request.mode == "stop":
                held = held or await service.terminal.active(include_apps=True)
            if not service.activity.prepare_sleep(
                request.idle_for, held=held, generation=generation
            ):
                return SleepPrepared(prepared=False)
            if request.mode == "hibernate":
                try:
                    await recovery.prepare(service, request.operation_id)
                except (OSError, ValueError, TimeoutError) as error:
                    recovery.fail()
                    raise HTTPException(409, str(error)) from error
                return SleepPrepared(
                    prepared=True, mode="hibernate", operation_id=request.operation_id
                )
            await service.browsers.close()
            recovery.prepare_ordinary_stop()
            return SleepPrepared(prepared=True)

    @app.post("/machine/resume")
    async def resume() -> MachineReleased | RecoveryStatus:
        async with lifecycle:
            if recovery.status.mode == "hibernate" and recovery.status.phase != "awake":
                try:
                    return await recovery.resume()
                except (OSError, ValueError, TimeoutError) as error:
                    recovery.fail()
                    raise HTTPException(503, str(error)) from error
            service.activity.resume()
            if recovery.status.mode == "hibernate":
                return recovery.status
            return MachineReleased()

    @app.get("/machine/recovery")
    async def status() -> RecoveryStatus:
        return recovery.status

    @app.post("/machine/reconcile")
    async def reconcile(request: MachineRecovery) -> RecoveryStatus:
        async with lifecycle:
            try:
                return await recovery.reconcile(service, request)
            except (OSError, ValueError, TimeoutError) as error:
                recovery.fail()
                raise HTTPException(409, str(error)) from error


async def held_revocation(request: Request, service: IdleService, recovery: Recovery) -> Response:
    """A stopped/deleted execution can lose authority while all ordinary work stays held."""
    try:
        task = TaskClaimRequest.model_validate_json(await request.body())
        await recovery.revoke(service, task, deleted=request.url.path == "/tasks/delete")
        return JSONResponse(Released().model_dump())
    except ValidationError:
        return JSONResponse({"error": "Invalid revocation."}, status_code=422)
    except BrowserRefusal as error:
        return JSONResponse({"error": str(error)}, status_code=error.status)
