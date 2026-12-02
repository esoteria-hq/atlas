"""Waiting in a test for a task to reach a status."""

import time

from tests.api.model_calls import deciding
from tests.api.rpc import Json, Rpc
from tests.waits import HANG_GUARD


def wait_for(rpc: Rpc, task_id: str, status: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    task: Json = {"status": "unknown"}
    while time.monotonic() < deadline:
        task = next(
            t for t in rpc.call("task.list", {"task_id": task_id})["tasks"] if t["id"] == task_id
        )
        if task["status"] == status and not deciding():
            return task
        time.sleep(0.01)
    raise AssertionError(
        f"Expected {status}, got {task['status']}: {task.get('result')} {task.get('steps')}"
    )
