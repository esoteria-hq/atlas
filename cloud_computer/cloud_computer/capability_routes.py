"""Task-owned app and file routes, independent of the service's lifecycle assembly."""

import asyncio
import base64
import binascii

from fastapi import FastAPI

from cloud_computer.browser import NotAllowed
from cloud_computer.browsers import Browsers
from cloud_computer.computer import Computer
from cloud_computer.contracts import (
    ComputerActionRequest,
    ComputerObservation,
    ComputerOpenRequest,
    FileDeleted,
    FileDeleteRequest,
    FileLines,
    FileLinesRequest,
    FilePatched,
    FilePatchRequest,
    FileSearch,
    FileSearchRequest,
    FileUploaded,
    FileUploadRequest,
    FileWriteRequest,
    FileWritten,
    ManagedCommand,
    MovedIn,
    MoveList,
    Released,
    SessionRequest,
)
from cloud_computer.files import FileRefusal
from cloud_computer.storage import Storage
from cloud_computer.terminal import Terminal
from cloud_computer.workspaces import Workspaces


def add_computer_routes(
    app: FastAPI, browsers: Browsers, terminal: Terminal, computer: Computer
) -> None:
    @app.post("/computer/open")
    async def open_app(request: ComputerOpenRequest) -> ManagedCommand:
        display = browsers.current.display
        if display is None or request.task_id is None:
            raise NotAllowed("Native apps require a task-owned Linux display.")
        await browsers.current.browser.check_capture()
        opened = await terminal.open_app(
            request.session_id,
            request.task_id,
            display.number,
            request.app,
            request.path,
            request.folder,
        )
        await computer.ready(display, request.app)
        return opened

    @app.post("/computer/observe")
    async def observe(request: SessionRequest) -> ComputerObservation:
        display = browsers.current.display
        if display is None or request.task_id is None:
            raise NotAllowed("Observe a task-owned Linux display.")
        await browsers.current.browser.check_capture()
        return await computer.observe(
            request.task_id,
            display,
            (browsers.current.control.epoch, browsers.leases.fence(request.task_id)),
        )

    @app.post("/computer/action")
    async def action(request: ComputerActionRequest) -> Released:
        display = browsers.current.display
        if display is None or request.task_id is None:
            raise NotAllowed("Act only on a task-owned Linux display.")
        await browsers.current.browser.check_capture()
        await computer.action(
            request,
            display,
            (browsers.current.control.epoch, browsers.leases.fence(request.task_id)),
        )
        return Released()


def add_file_routes(app: FastAPI, workspaces: Workspaces, storage: Storage) -> None:
    """Atlas's files in the downloads and work folders (`files.py`), off the event loop; and
    moving the old folders into the home folder, one move at a time (`moving_in.py`)."""
    moving = asyncio.Lock()

    @app.post("/home/move-in")
    async def move_in(request: MoveList) -> MovedIn:
        async with moving:
            return await asyncio.to_thread(workspaces.move_in, request)

    @app.post("/files/delete")
    async def delete(request: FileDeleteRequest) -> FileDeleted:
        def move() -> FileDeleted:
            with workspaces.changing(request.task_id, request.folder, request.path):
                return workspaces.delete(request.task_id, request.folder, request.path)

        return await asyncio.to_thread(move)

    @app.post("/files/lines")
    async def lines(request: FileLinesRequest) -> FileLines:
        return await asyncio.to_thread(
            workspaces.files(request.task_id, request.folder).lines,
            request.session_id,
            request.path,
            request.offset,
            request.limit,
        )

    @app.post("/files/search")
    async def search(request: FileSearchRequest) -> FileSearch:
        return await asyncio.to_thread(
            lambda: workspaces.files(request.task_id, request.folder).search(
                request.path,
                request.pattern,
                files=request.target == "files",
                glob=request.file_glob,
                context=request.context,
                skip=request.offset,
                wanted=request.limit,
            )
        )

    @app.post("/files/write")
    async def write(request: FileWriteRequest) -> FileWritten:
        def save() -> FileWritten:
            files = workspaces.files(request.task_id, request.folder)
            with workspaces.changing(request.task_id, request.folder, request.path):
                return files.write(
                    request.session_id,
                    request.path,
                    request.content,
                    expected_digest=request.expected_digest,
                    admit=storage.admit,
                )

        return await asyncio.to_thread(save)

    @app.post("/files/upload")
    async def upload(request: FileUploadRequest) -> FileUploaded:
        try:
            data = base64.b64decode(request.content_base64, validate=True)
        except binascii.Error:
            raise FileRefusal("content_base64 isn't base64.") from None

        def save() -> FileUploaded:
            files = workspaces.files(request.task_id, request.folder)
            with workspaces.changing(request.task_id, request.folder, request.path):
                return files.upload(
                    request.session_id,
                    request.path,
                    data,
                    request.offset,
                    end=request.end,
                    admit=storage.admit,
                )

        return await asyncio.to_thread(save)

    @app.post("/files/patch")
    async def patch(request: FilePatchRequest) -> FilePatched:
        def save() -> FilePatched:
            files = workspaces.files(request.task_id, request.folder)
            with workspaces.changing(request.task_id, request.folder, request.path):
                return files.patch(
                    request.session_id,
                    request.path,
                    request.old_string,
                    request.new_string,
                    every=request.replace_all,
                    admit=storage.admit,
                )

        return await asyncio.to_thread(save)
