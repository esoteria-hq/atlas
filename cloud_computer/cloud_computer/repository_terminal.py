"""Trusted repository transfers into a checkout in the task folder (or, for a request naming no
task folder, the task's private work folder), in the ordinary task sandbox."""

from __future__ import annotations

import json
import os
import shlex
import sys
import tempfile
from contextvars import ContextVar
from pathlib import Path
from typing import TYPE_CHECKING, cast

from cloud_computer.contracts import RepositoryRequest
from cloud_computer.files import FileRefusal

if TYPE_CHECKING:
    from cloud_computer.terminal import LocalTerminal

INPUT: ContextVar[int | None] = ContextVar("repository_input", default=None)


async def work(
    terminal: LocalTerminal, request: RepositoryRequest, data: Path, sandbox: bool
) -> dict[str, str]:
    if request.task_id is None:
        raise FileRefusal("Repository work must belong to a task.")
    expected = "repositories/" + request.checkout_id
    output = f"repo-{request.checkout_id}.json"
    body = request.model_dump()
    if request.folder is not None:
        # In the task folder, so every task of the chat reaches it; the sandbox shows the home
        # folder at its own path.
        if request.path != expected:
            raise FileRefusal("Use this checkout's path in the task folder.")
        downloads, _ = terminal.workspaces.downloads()
        root = terminal.workspaces.task_folder(request.folder) / expected
        body.update(root=str(root), output=str(downloads / output))
    else:
        if request.path != "work/" + expected:
            raise FileRefusal("Use this checkout's private path.")
        root = terminal.folder(request.task_id, "work") / expected
        downloads = terminal.folder(request.task_id, "downloads")
        body.update(
            root="/" + request.path if sandbox else str(root),
            output="/downloads/" + output if sandbox else str(downloads / output),
        )
    transfer = data / "repository-transfers"
    transfer.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryFile(dir=transfer) as stream:
        stream.write(json.dumps(body).encode())
        stream.flush()
        stream.seek(0)
        descriptor = os.dup(stream.fileno())
        helper = Path(__file__).with_name("repository_helper.py")
        command = "python3 " + shlex.quote(str(helper)) + " /run/repository.json"
        if not sandbox:
            command = (
                shlex.quote(sys.executable)
                + " "
                + shlex.quote(str(helper))
                + " /dev/fd/"
                + str(descriptor)
            )
        token = INPUT.set(descriptor)
        try:
            result = await terminal.run(
                request.session_id, command, 120, request.task_id, folder=request.folder
            )
        finally:
            INPUT.reset(token)
            os.close(descriptor)
    if result.exit_code != 0 or result.stopped or result.timed_out:
        raise FileRefusal("Repository transfer was not confirmed. " + result.output[:1000])
    return cast(dict[str, str], json.loads(result.output))
