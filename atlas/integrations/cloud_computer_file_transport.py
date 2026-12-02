"""Cloud file-byte requests, preserving task identity, task folder and dispatch guards."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

import httpx

from atlas.integrations.cloud_computer_types import Asker


class FileSender(Protocol):
    def __call__(
        self,
        path: str,
        body: dict[str, Any],
        *,
        session_id: str | None = None,
        before_dispatch: Callable[[], None] | None = None,
    ) -> Awaitable[httpx.Response]: ...


async def file_response(
    send: FileSender,
    endpoint: str,
    path: str,
    expected_digest: str | None,
    task_id: str | None,
    epoch: int | None,
    asker: Asker | None,
    folder: str | None = None,
) -> httpx.Response:
    """Read/info requests retain their existing artifact identity and task folder; live reads
    recheck authority immediately before dispatch."""
    body: dict[str, Any] = {"path": path}
    if expected_digest:
        body["expected_digest"] = expected_digest
    if asker is not None:
        task_id, epoch, folder = asker.task_id, asker.epoch, asker.folder
    if folder:
        body["folder"] = folder
    if task_id:
        body["task_id"] = task_id
    if epoch is not None:
        body["epoch"] = epoch
    return await send(
        endpoint,
        body,
        session_id=asker.session_id if asker else None,
        before_dispatch=asker.before_dispatch if asker else None,
    )
