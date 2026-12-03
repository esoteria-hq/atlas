"""Persistent cloud execution fences reject older owners and stopped task operations."""

import functools
import json
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

from cloud_computer.browser import RepTookOver
from cloud_computer.contracts_base import task_digest
from cloud_computer.file_flags import NOFOLLOW


def _one_at_a_time[**P, R](change: Callable[P, R]) -> Callable[P, R]:
    """A change of fences, done whole before the next starts. Requests for one task arrive
    together (a sync route runs in a worker thread beside the event loop): two claims shared one
    temporary file, and a claim that read before a Stop could write over it."""

    @functools.wraps(change)
    def locked(*args: P.args, **kwargs: P.kwargs) -> R:
        with _CHANGING:
            return change(*args, **kwargs)

    return locked


_CHANGING = threading.RLock()


class Leases:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    def awake(self) -> None:
        """The service starting: claims are taken again. A ceiling's quiesce is followed by an
        ordinary stop, and the broker wakes a machine only while it has hours left (an admin may
        raise them mid-month), so a ceiling marker never outlasts that stop."""
        (self._folder / "ceiling-month").unlink(missing_ok=True)

    @_one_at_a_time
    def quiesce(self) -> None:
        (self._folder / "ceiling-month").write_text(time.strftime("%Y-%m", time.gmtime()))
        for file in self._folder.glob("*.json"):
            record = json.loads(file.read_text())
            record["stopped"] = True
            temporary = file.with_suffix(".quiesce")
            temporary.write_text(json.dumps(record))
            temporary.replace(file)

    def _available(self) -> None:
        marker = self._folder / "ceiling-month"
        if marker.exists() and marker.read_text() == time.strftime("%Y-%m", time.gmtime()):
            raise RepTookOver("The computer hour allowance is exhausted. Its work is paused.")

    @_one_at_a_time
    def claim(self, task_id: str, epoch: int) -> None:
        self._available()
        previous = self._read(task_id)
        if self.deleted(task_id):
            raise RepTookOver("This task was deleted and cannot be recreated.")
        if previous and (
            epoch < previous[0]
            or epoch == previous[0]
            and (previous[1] or not self.active(task_id) and not self._released(task_id))
        ):
            raise RepTookOver("This task execution was superseded or stopped.")
        self._write(task_id, epoch, False)

    @_one_at_a_time
    def stop(self, task_id: str, epoch: int) -> bool:
        previous = self._read(task_id)
        if previous is None or epoch >= previous[0]:
            self._write(task_id, epoch, True)
            return True
        return False

    @_one_at_a_time
    def delete(self, task_id: str, epoch: int) -> None:
        previous = self._read(task_id)
        if previous and epoch < previous[0]:
            raise RepTookOver("A newer execution owns this task; cleanup was refused.")
        self._write(task_id, epoch, True, deleted=True)

    def deleted(self, task_id: str) -> bool:
        file = self._path(task_id)
        return bool(json.loads(file.read_text()).get("deleted")) if file.exists() else False

    def stopped(self, task_id: str) -> bool:
        previous = self._read(task_id)
        return previous is not None and previous[1]

    def validate(self, task_id: str | None, epoch: int | None) -> None:
        self._available()
        if task_id is None:
            return
        previous = self._read(task_id)
        if previous is None:
            if epoch is not None:
                raise RepTookOver("Claim this task execution before asking it to act.")
            return
        if previous != (epoch, False) or not self.active(task_id):
            raise RepTookOver("This task execution was superseded or stopped.")

    def validate_parked(self, task_id: str | None, *, sending: bool) -> None:
        """The rep decides a page its task parked while that task waits for them, so no live
        lease is asked for. A deleted task's page is gone, and a stopped task's is never sent
        (it may still be shown to the rep, or let go of)."""
        self._available()
        if task_id is None:
            return
        if self.deleted(task_id):
            raise RepTookOver("This task was deleted, so its page is gone.")
        previous = self._read(task_id)
        if sending and previous is not None and previous[1]:
            raise RepTookOver("This task was stopped, so its page wasn't sent.")

    def validate_artifact(self, task_id: str | None, epoch: int | None) -> None:
        """Authenticated read/immutable publication retains Stop; it never renews execution.

        Only an older execution is superseded, or a deleted task's. The engine starts each
        execution at a new epoch and tells this fence only when that execution first acts here,
        so one reading before it acts is the task's own: a task woken by its coding job's end
        reading the job, or a new message's task, never heard of here, attaching a job's file.
        Every Stop and deletion received leaves a record, so a task with none has nothing to
        fence."""
        self._available()
        if task_id is None:
            return
        previous = self._read(task_id)
        if self.deleted(task_id) or (previous and (epoch is None or epoch < previous[0])):
            raise RepTookOver("This artifact belongs to a deleted or superseded task execution.")

    def validate_retained(self, task_id: str | None, _epoch: int | None = None) -> None:
        if task_id is None or self.deleted(task_id):
            raise RepTookOver("Choose a retained recording from an existing task.")

    def artifact_epoch(self, task_id: str) -> int | None:
        previous = self._read(task_id)
        return previous[0] if previous else None

    def active(self, task_id: str | None) -> bool:
        """A live engine lease pins its browser across model/API gaps, until release."""
        if task_id is None or not self._path(task_id).exists():
            return False
        record = json.loads(self._path(task_id).read_text())
        return not record["stopped"] and record.get("lease_until", 0) > time.time()

    def _released(self, task_id: str) -> bool:
        return bool(json.loads(self._path(task_id).read_text()).get("released"))

    @_one_at_a_time
    def release(self, task_id: str | None) -> None:
        if task_id and (previous := self._read(task_id)):
            self._write(task_id, previous[0], previous[1], released=True)

    @_one_at_a_time
    def restore_execution(self, task_id: str, epoch: int, *, active: bool) -> bool:
        """Adopt current recovery authority atomically; an equal/newer Stop or deletion wins.

        Waiting work advances only its retained-artifact fence, without an execution lease.
        """
        if active:
            self._available()
        previous = self._read(task_id)
        if (
            self.deleted(task_id)
            or previous
            and (epoch < previous[0] or epoch == previous[0] and previous[1])
        ):
            return False
        self._write(task_id, epoch, False, released=not active)
        return True

    @_one_at_a_time
    def restore_authority(
        self, task_id: str, epoch: int, *, stopped: bool, deleted: bool = False
    ) -> None:
        """Verified recovery installs current authority without activating an execution lease."""
        previous = self._read(task_id)
        if previous and epoch < previous[0] or self.deleted(task_id) and not stopped:
            raise RepTookOver(
                "The restored task authority conflicts with a newer deletion or epoch."
            )
        self._write(task_id, epoch, stopped or deleted, deleted=deleted, released=True)

    @_one_at_a_time
    def renew(self, task_id: str, epoch: int) -> None:
        self.validate(task_id, epoch)
        if self._read(task_id):
            self._write(task_id, epoch, False)

    def fence(self, task_id: str | None) -> int:
        record = self._read(task_id) if task_id else None
        return record[0] * 2 + int(record[1]) if record else 0

    def _read(self, task_id: str) -> tuple[int, bool] | None:
        file = self._path(task_id)
        if not file.exists():
            return None
        try:
            record = json.loads(file.read_text())
            return int(record["epoch"]), bool(record["stopped"])
        except (ValueError, KeyError, OSError):
            raise RepTookOver("This task's execution fence cannot be verified.") from None

    @_one_at_a_time
    def _write(
        self,
        task_id: str,
        epoch: int,
        stopped: bool,
        *,
        deleted: bool = False,
        released: bool = False,
    ) -> None:
        file = self._path(task_id)
        temporary = file.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(
                {
                    "task_id": task_id,
                    "epoch": epoch,
                    "stopped": stopped,
                    "deleted": deleted or self.deleted(task_id),
                    "lease_until": 0 if stopped or released else time.time() + 90,
                    "released": released,
                },
                stream,
            )
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(file)

    def _path(self, task_id: str) -> Path:
        return self._folder / (task_digest(task_id) + ".json")
