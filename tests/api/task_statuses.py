"""Reading a task over the wire, and waiting for it to reach a status."""

from typing import Any

from tests.api.rpc import Rpc
from tests.waits import until

type Json = dict[str, Any]


def task_of(rpc: Rpc, task_id: str) -> Json:
    listed = rpc.call("task.list", {"task_id": task_id})["tasks"]
    return next(task for task in listed if task["id"] == task_id)


def until_status(rpc: Rpc, task_id: str, *statuses: str) -> Json:
    def reached() -> Json | None:
        task = task_of(rpc, task_id)
        return task if task["status"] in statuses else None

    return until(reached)
