"""Authenticated capacity settings and readable cloud storage accounting."""

import asyncio

from fastapi import FastAPI

from cloud_computer.contracts import Released, StorageEntry, StoragePolicyRequest, StorageStatus
from cloud_computer.storage import Storage


def add_storage_routes(app: FastAPI, storage: Storage) -> None:
    @app.post("/storage/configure")
    async def configure(request: StoragePolicyRequest) -> Released:
        await asyncio.to_thread(storage.configure, request.project_bytes, request.free_bytes)
        return Released()

    @app.get("/storage")
    async def status() -> StorageStatus:
        sample = await asyncio.to_thread(storage.sample)
        return StorageStatus(
            used_bytes=sample.used_bytes,
            limit_bytes=sample.limit_bytes,
            warning=sample.warning,
            free_bytes=sample.free_bytes,
            total_bytes=sample.total_bytes,
            pressure=sample.pressure,
            episode_id=sample.episode_id,
            largest=[
                StorageEntry(path=each.path, bytes=each.bytes, kind=each.kind)
                for each in sample.largest
            ],
        )
