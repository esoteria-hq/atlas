"""A task's browser that nothing has used for a while has its pages frozen, so their scripts and
animations stop costing the machine; the next use thaws them. Measured 2026-10-21: two idle tabs
on marketing pages kept Chrome at about four CPU cores; frozen, about 2% of one."""

import time
from pathlib import Path

from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of

OWNER = {"session_id": "idle", "trigger": "chat", "task_id": "idle-task"}


def counted(client: TestClient) -> int:
    """The counter page's count, read from its title."""
    return int(client.post("/browser/snapshot", json=OWNER).json()["title"])


def test_an_idle_tasks_page_stops_running_until_it_is_used_again(
    tmp_path: Path, pages: str
) -> None:
    app = create_app(data_dir=tmp_path, key_hash=hash_of("k"), headless=True, freeze_after=0.3)
    with TestClient(app, headers={"Authorization": "Bearer k"}) as client:
        client.post("/browser/navigate", json={**OWNER, "url": f"{pages}/counter.html"})
        started = counted(client)
        client.post("/browser/release", json=OWNER)
        time.sleep(3)  # idle: frozen after about 0.3 s
        woken = counted(client)  # a read thaws it, and the task holds the browser again
        time.sleep(2)
        running = counted(client)

    assert woken - started < 25  # 60 at full speed over those 3 s
    assert running - woken >= 25  # about 40 at full speed over 2 s
