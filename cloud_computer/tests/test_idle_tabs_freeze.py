"""A task's browser that nothing has used for a while has its pages frozen, so their scripts and
animations stop costing the machine; the next use thaws them."""

import asyncio
import time
from pathlib import Path
from typing import cast

from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.browser import Browser
from cloud_computer.browsers import Browsers, OwnedBrowser
from cloud_computer.keys import hash_of
from cloud_computer.screen import Control
from cloud_computer.turns import Turns

OWNER = {"session_id": "idle", "trigger": "chat", "task_id": "idle-task"}


def counted(client: TestClient) -> int:
    return int(client.post("/browser/snapshot", json=OWNER).json()["title"])


def test_an_idle_tasks_page_stops_running_until_it_is_used_again(
    tmp_path: Path, pages: str
) -> None:
    app = create_app(data_dir=tmp_path, key_hash=hash_of("k"), headless=True, freeze_after=0.3)
    with TestClient(app, headers={"Authorization": "Bearer k"}) as client:
        client.post("/browser/navigate", json={**OWNER, "url": f"{pages}/counter.html"})
        started = counted(client)
        client.post("/browser/release", json=OWNER)
        time.sleep(3)
        woken = counted(client)
        time.sleep(2)
        running = counted(client)

    assert woken - started < 25
    assert running - woken >= 25


class _Pages:
    running = True

    def __init__(self) -> None:
        self.states: list[str] = []

    async def set_pages_state(self, state: str) -> None:
        self.states.append(state)


def test_a_request_waits_out_a_freeze_under_way_and_finds_its_pages_running() -> None:
    pages = _Pages()

    async def requested_during_a_freeze() -> bool:
        entry = OwnedBrowser(
            None, cast(Browser, pages), Control(), cast(Turns, None), asyncio.Lock(), 0
        )
        async with entry.frost:
            request = asyncio.ensure_future(Browsers._thaw(cast(Browsers, None), entry))  # pyright: ignore[reportPrivateUsage] - the step a request takes before it runs
            await asyncio.sleep(0.05)
            waited = not request.done()
            await pages.set_pages_state("frozen")
            entry.frozen = True
        await request
        return waited

    assert asyncio.run(requested_during_a_freeze())
    assert pages.states == ["frozen", "active"]
