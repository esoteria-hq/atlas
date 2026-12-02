"""The password managers' routes, on the task's browser behind the app's task, control and turn
guards: each manager's status, connecting one, and a manager's fill on the page in front."""

from fastapi import FastAPI

from cloud_computer.contracts_base import BrowserRequest
from cloud_computer.contracts_password_managers import (
    ManagerConnectRequest,
    ManagerFill,
    ManagerFillRequest,
    ManagerStatus,
    PasswordManagers,
)
from cloud_computer.service import Service


def add_password_manager_routes(app: FastAPI, service: Service) -> None:
    @app.post("/browser/password-managers")
    async def password_managers(request: BrowserRequest) -> PasswordManagers:
        return await service.browser.managers.status()

    @app.post("/browser/password-managers/fill")
    async def fill_with_manager(request: ManagerFillRequest) -> ManagerFill:
        return await service.browser.managers.fill(request)

    @app.post("/browser/password-managers/connect")
    async def connect_manager(request: ManagerConnectRequest) -> ManagerStatus:
        return await service.browser.managers.connect(request.manager)
