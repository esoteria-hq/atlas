"""Credential-free repository import/export under the same Task and writer boundary."""

from fastapi import FastAPI

from cloud_computer.contracts import RepositoryRequest, RepositoryResult
from cloud_computer.terminal import Terminal


def add_repository_routes(app: FastAPI, terminal: Terminal) -> None:
    @app.post("/repositories/work")
    async def work(request: RepositoryRequest) -> RepositoryResult:
        return RepositoryResult.model_validate(await terminal.repository(request))
