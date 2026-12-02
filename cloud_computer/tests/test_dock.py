"""The dock's buttons ask the service over the display's private launch socket, and the service
opens an app only while the rep holds the cloud computer."""

import asyncio
import os
import stat
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from cloud_computer.browser import NotAllowed
from cloud_computer.dock import ask_launch, serve_launches
from cloud_computer.rep_launch import open_for_rep


@pytest.fixture
def socket_path() -> Iterator[Path]:
    # A short folder: a Unix socket's path is limited to about a hundred characters.
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        yield Path(folder) / "launch.sock"


def run_with_server(path: Path, launch: object, asks: list[str]) -> list[str]:
    async def exercise() -> list[str]:
        server = await serve_launches(path, launch)  # pyright: ignore[reportArgumentType] - each test hands in its own stand-in launcher
        try:
            return [await asyncio.to_thread(ask_launch, path, app) for app in asks]
        finally:
            server.close()
            await server.wait_closed()

    return asyncio.run(exercise())


def test_a_dock_app_is_launched_and_anything_else_refused(socket_path: Path) -> None:
    launched: list[str] = []

    async def launch(app: str) -> None:
        launched.append(app)

    replies = run_with_server(socket_path, launch, ["terminal", "rm -rf /", "chrome", "editor"])

    assert replies[0] == "ok"
    assert replies[1].startswith("refused:")
    assert replies[2] == "ok"
    assert replies[3] == "ok"
    assert launched == ["terminal", "chrome", "editor"]


def test_the_launch_socket_is_the_service_users_alone(socket_path: Path) -> None:
    async def launch(app: str) -> None:
        return None

    async def exercise() -> int:
        server = await serve_launches(socket_path, launch)
        try:
            return stat.S_IMODE(os.stat(socket_path).st_mode)
        finally:
            server.close()
            await server.wait_closed()

    assert asyncio.run(exercise()) == 0o600


def test_a_refused_launch_says_why(socket_path: Path) -> None:
    async def launch(app: str) -> None:
        raise NotAllowed("Take over to open apps from the dock.")

    assert run_with_server(socket_path, launch, ["files"]) == [
        "refused: Take over to open apps from the dock."
    ]


class FakeTerminal:
    def __init__(self) -> None:
        self.opened: list[tuple[str, str, int, str, str | None, str | None]] = []

    async def open_app(
        self,
        session_id: str,
        task_id: str,
        display: int,
        app: str,
        path: str | None,
        folder: str | None = None,
    ) -> None:
        self.opened.append((session_id, task_id, display, app, path, folder))


def test_only_the_rep_holding_the_computer_opens_an_app() -> None:
    terminal = FakeTerminal()
    fronted: list[int] = []

    async def front_chrome(display: int) -> None:
        fronted.append(display)

    async def exercise(holder: str, app: str) -> None:
        await open_for_rep(
            app,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values, and wrong ones, as plain strings
            holder=holder,  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values, and wrong ones, as plain strings
            task_id="task-1",
            session_id="session-1",
            display=101,
            folder="chats/Lead list",
            terminal=terminal,  # pyright: ignore[reportArgumentType] - a stand-in terminal with only what the dock calls
            front_chrome=front_chrome,
        )

    with pytest.raises(NotAllowed, match="Take over"):
        asyncio.run(exercise("atlas", "terminal"))
    assert terminal.opened == [] and fronted == []

    asyncio.run(exercise("rep", "terminal"))
    asyncio.run(exercise("rep", "chrome"))

    # In the task folder the task last asked in.
    assert terminal.opened == [("session-1", "task-1", 101, "terminal", None, "chats/Lead list")]
    assert fronted == [101]
