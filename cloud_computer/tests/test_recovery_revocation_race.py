"""A Stop arriving during OS recovery remains the cloud HTTP execution fence."""

import asyncio
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from cloud_computer.app import create_app
from cloud_computer.keys import hash_of
from tests.conftest import ASKER, KEY
from tests.test_hibernation import FencePeer


class DelayedFence(FencePeer):
    """Hold the external privileged kill acknowledgement while HTTP Stop is admitted."""

    def __init__(self) -> None:
        super().__init__()
        self.delay = False
        self.reached = threading.Event()
        self.continue_recovery = threading.Event()

    async def ask(self, operation: str, operation_id: str, groups: list[str]) -> dict[str, object]:
        if operation == "kill" and self.delay:
            self.reached.set()
            assert await asyncio.to_thread(self.continue_recovery.wait, 10)
        return await super().ask(operation, operation_id, groups)


def test_stop_while_cold_recovery_waits_cannot_be_replaced_by_earlier_authority(
    tmp_path: Path, pages: str
) -> None:
    fence = DelayedFence()
    task_id = "stop-during-recovery"
    owner = {**ASKER, "task_id": task_id, "epoch": 2}
    identity = "d" * 32

    def client() -> TestClient:
        return TestClient(
            create_app(
                data_dir=tmp_path, key_hash=hash_of(KEY), headless=True, workload_control=fence
            ),
            headers={"Authorization": f"Bearer {KEY}"},
        )

    with client() as before:
        assert before.post("/tasks/claim", json=owner).status_code == 200
        assert (
            before.post(
                "/browser/navigate", json={**owner, "url": pages + "/pricing.html"}
            ).status_code
            == 200
        )
        assert before.post("/browser/release", json=owner).status_code == 200
        assert before.post(
            "/machine/prepare-sleep",
            json={"mode": "hibernate", "operation_id": identity, "idle_for": 0},
        ).json()["prepared"]

    with client() as after, ThreadPoolExecutor(max_workers=2) as requests:
        fence.release = "development"
        assert after.post("/machine/resume").json()["restore"] == "cold"
        fence.delay = True
        recovery = requests.submit(
            after.post,
            "/machine/reconcile",
            json={
                "operation_id": identity,
                "tasks": [
                    {"task_id": owner["task_id"], "epoch": 2, "state": "retained", "active": True}
                ],
            },
        )
        try:
            assert fence.reached.wait(5)
            stopped = requests.submit(after.post, "/tasks/stop", json=owner)
            record = (
                tmp_path / "task-leases" / (hashlib.sha256(task_id.encode()).hexdigest() + ".json")
            )
            deadline = time.monotonic() + 5
            while not json.loads(record.read_text())["stopped"]:
                assert time.monotonic() < deadline
                time.sleep(0.01)
        finally:
            fence.continue_recovery.set()
        assert recovery.result(timeout=10).status_code == 200
        assert stopped.result(timeout=10).status_code == 200
        assert after.post("/tasks/claim", json=owner).status_code == 409
