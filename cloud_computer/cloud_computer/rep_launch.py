"""What a dock button opens: only while the rep holds the cloud computer, a native app through
the task's sandboxed launch (`terminal.open_app`, the task's session, so Hand back closes it) or
the task's Chrome brought to the front. An app opens in the task folder the task last asked in."""

from collections.abc import Awaitable, Callable
from typing import Literal

from cloud_computer.browser import NotAllowed
from cloud_computer.dock import DockApp
from cloud_computer.terminal import Terminal


async def open_for_rep(
    app: DockApp,
    *,
    holder: Literal["atlas", "rep"],
    task_id: str,
    session_id: str,
    display: int,
    folder: str | None,
    terminal: Terminal,
    front_chrome: Callable[[int], Awaitable[None]],
) -> None:
    if holder != "rep":
        raise NotAllowed("Take over to open apps from the dock.")
    if app == "chrome":
        await front_chrome(display)
    else:
        await terminal.open_app(session_id, task_id, display, app, None, folder)
