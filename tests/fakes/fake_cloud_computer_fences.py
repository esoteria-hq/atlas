"""Each task's execution fence on the pretend cloud computer (`tests.fakes.fake_cloud_computer`), as
the service keeps it (`cloud_computer/cloud_computer/leases.py`): the epoch the engine last claimed
or stopped a task at (and its separate browser-borrow epoch), and whether it was deleted. A claim
behind that epoch, or of a deleted task, is refused, and so is one at that epoch once it was
stopped or its lease ran out unreleased (`lapse`); so is a read of a route the service fences as
an artifact (`lease: artifact` in its wire: a job's receipt and transcript, a command's receipt, a
file's info and bytes) by an execution older than the task's own fence, or naming none. A task
never claimed, stopped or deleted has no fence, so its reads go: a new message's task attaches a
job's file before it acts.
"""

from typing import Any

import httpx

from atlas.integrations.cloud_computer_wire import wire
from tests.fakes.fake_cloud_computer_files import answer

type Json = dict[str, Any]

ARTIFACT_READS = frozenset(
    path for path, route in wire()["routes"].items() if route["properties"]["lease"] == "artifact"
)


class TaskFences:
    def __init__(self) -> None:
        self._epochs: dict[str, int] = {}
        self._browser_epochs: dict[str, int] = {}
        self._deleted: set[str] = set()
        self._stopped: set[str] = set()
        self._browser_stopped: set[str] = set()
        self._lapsed: set[str] = set()
        self._browser_lapsed: set[str] = set()

    def claim(self, body: Json) -> httpx.Response:
        task_id, epoch = body["task_id"], body["epoch"]
        browser_only = bool(body.get("browser_only"))
        if task_id in self._deleted:
            return answer(409, {"error": "This task was deleted and cannot be recreated."})
        epochs = self._browser_epochs if browser_only else self._epochs
        stopped = self._browser_stopped if browser_only else self._stopped
        lapsed = self._browser_lapsed if browser_only else self._lapsed
        previous = epochs.get(task_id, epoch)
        ended = task_id in stopped or task_id in lapsed
        if epoch < previous or epoch == previous and ended:
            return answer(409, {"error": "This task execution was superseded or stopped."})
        epochs[task_id] = epoch
        stopped.discard(task_id)
        lapsed.discard(task_id)
        if not browser_only and epoch >= self._browser_epochs.get(task_id, epoch):
            self._browser_epochs[task_id] = epoch
            self._browser_stopped.discard(task_id)
            self._browser_lapsed.discard(task_id)
        return answer(200, {})

    def release(self, body: Json) -> None:
        task_id = body.get("task_id")
        if task_id is None:
            return
        self._browser_lapsed.discard(task_id)
        if self._browser_epochs.get(task_id, 0) <= self._epochs.get(task_id, 0):
            self._lapsed.discard(task_id)

    def lapse(self, task_id: str) -> None:
        """`task_id`'s lease ran out and no release came, as when the engine restarted mid-run."""
        self._lapsed.add(task_id)
        self._browser_lapsed.add(task_id)

    def stop(self, body: Json) -> None:
        task_id, epoch = body.get("task_id"), body.get("epoch")
        if task_id is None or epoch is None:
            return
        if body.get("browser_only"):
            if epoch >= self._browser_epochs.get(task_id, epoch):
                self._browser_epochs[task_id] = epoch
                self._browser_stopped.add(task_id)
            return
        if epoch >= self._epochs.get(task_id, epoch):
            self._epochs[task_id] = epoch
            self._stopped.add(task_id)
            if epoch >= self._browser_epochs.get(task_id, epoch):
                self._browser_epochs[task_id] = epoch
                self._browser_stopped.add(task_id)

    def delete(self, body: Json) -> None:
        self.stop(body)
        if body.get("task_id") is not None:
            self._deleted.add(body["task_id"])

    def refused(self, path: str, body: Json) -> httpx.Response | None:
        """The service's refusal of `body`'s read of `path`, or None when it may read."""
        task_id = body.get("task_id")
        if path not in ARTIFACT_READS or task_id is None:
            return None
        fence, epoch = self._epochs.get(task_id), body.get("epoch")
        if task_id in self._deleted or fence is not None and (epoch is None or epoch < fence):
            return answer(
                409, {"error": "This artifact belongs to a deleted or superseded task execution."}
            )
        return None
