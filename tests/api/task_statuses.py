"""Reading a task over the wire, and waiting for it to reach a status."""

import time
from typing import Any

from tests.api.rpc import Rpc
from tests.waits import HANG_GUARD

type Json = dict[str, Any]


def task_of(rpc: Rpc, task_id: str) -> Json:
    listed = rpc.call("task.list", {"task_id": task_id})["tasks"]
    return next(task for task in listed if task["id"] == task_id)


def until_status(rpc: Rpc, task_id: str, *statuses: str) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        task = task_of(rpc, task_id)
        if task["status"] in statuses:
            return task
        time.sleep(0.01)
    raise AssertionError(f"the task never reached {statuses}")
