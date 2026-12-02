"""Authenticated capacity settings and readable cloud storage accounting."""

import asyncio

from fastapi import FastAPI

from cloud_computer.contracts import Released, StoragePolicyRequest, StorageStatus
from cloud_computer.storage import Storage


def add_storage_routes(app: FastAPI, storage: Storage) -> None:
    @app.post("/storage/configure")
    async def configure(request: StoragePolicyRequest) -> Released:
        await asyncio.to_thread(storage.configure, request.project_bytes, request.free_bytes)
        return Released()

    @app.get("/storage")
    async def status() -> StorageStatus:
        used = await asyncio.to_thread(storage.used)
        return StorageStatus(
            used_bytes=used,
            limit_bytes=storage.project_bytes,
            warning=used >= storage.project_bytes * 0.8,
        )
