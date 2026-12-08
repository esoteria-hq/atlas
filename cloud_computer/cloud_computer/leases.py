"""Persistent cloud execution fences reject older owners and stopped task operations."""

import functools
import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from cloud_computer.browser import RepTookOver
from cloud_computer.contracts_base import task_digest
from cloud_computer.file_flags import NOFOLLOW


def _one_at_a_time[**P, R](change: Callable[P, R]) -> Callable[P, R]:
    """FastAPI runs a sync route in a worker thread, so two requests can change fences at once."""

    @functools.wraps(change)
    def locked(*args: P.args, **kwargs: P.kwargs) -> R:
        with _CHANGING:
            return change(*args, **kwargs)

    return locked


_CHANGING = threading.RLock()
_CEILING = "ceiling-month"


@dataclass(frozen=True)
class _Lease:
    epoch: int
    stopped: bool
    deleted: bool
    lease_until: float
    released: bool
    browser_epoch: int
    browser_stopped: bool
    browser_lease_until: float
    browser_released: bool

    def slot(self, *, browser: bool) -> tuple[int, bool, float, bool]:
        if browser:
            return (
                self.browser_epoch,
                self.browser_stopped,
                self.browser_lease_until,
                self.browser_released,
            )
        return (self.epoch, self.stopped, self.lease_until, self.released)

    def slot_active(self, *, browser: bool) -> bool:
        _, stopped, lease_until, _ = self.slot(browser=browser)
        return not stopped and lease_until > time.time()


class Leases:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)

    def lift_hour_ceiling(self) -> None:
        """The service starting lifts the ceiling the last quiesce set, whether the broker
        started the machine or the service restarted after a crash."""
        (self._folder / _CEILING).unlink(missing_ok=True)

    @_one_at_a_time
    def quiesce(self) -> None:
        (self._folder / _CEILING).write_text(time.strftime("%Y-%m", time.gmtime()))
        for file in self._folder.glob("*.json"):
            record = json.loads(file.read_text())
            record["stopped"] = True
            record["browser_stopped"] = True
            temporary = file.with_suffix(".quiesce")
            temporary.write_text(json.dumps(record))
            temporary.replace(file)

    def _available(self) -> None:
        marker = self._folder / _CEILING
        if marker.exists() and marker.read_text() == time.strftime("%Y-%m", time.gmtime()):
            raise RepTookOver("The computer hour allowance is exhausted. Its work is paused.")

    @_one_at_a_time
    def claim(self, task_id: str, epoch: int, *, browser_only: bool = False) -> None:
        self._available()
        previous = self._load(task_id)
        if previous and previous.deleted:
            raise RepTookOver("This task was deleted and cannot be recreated.")
        if previous:
            prev_epoch, prev_stopped, _, prev_released = previous.slot(browser=browser_only)
            if epoch < prev_epoch or (
                epoch == prev_epoch
                and (
                    prev_stopped
                    or not previous.slot_active(browser=browser_only)
                    and not prev_released
                )
            ):
                raise RepTookOver("This task execution was superseded or stopped.")
        until = time.time() + 90
        if browser_only:
            base = previous or _Lease(0, False, False, 0, True, epoch, False, until, False)
            updated = replace(
                base,
                browser_epoch=epoch,
                browser_stopped=False,
                browser_lease_until=until,
                browser_released=False,
            )
        else:
            keep_browser = previous is not None and previous.browser_epoch > epoch
            updated = _Lease(
                epoch=epoch,
                stopped=False,
                deleted=False,
                lease_until=until,
                released=False,
                browser_epoch=previous.browser_epoch if keep_browser else epoch,
                browser_stopped=previous.browser_stopped if keep_browser else False,
                browser_lease_until=previous.browser_lease_until if keep_browser else until,
                browser_released=previous.browser_released if keep_browser else False,
            )
        self._save(task_id, updated)

    @_one_at_a_time
    def stop(self, task_id: str, epoch: int, *, browser_only: bool = False) -> bool:
        previous = self._load(task_id)
        if browser_only:
            if previous is None:
                self._save(task_id, _Lease(0, False, False, 0, True, epoch, True, 0, False))
                return True
            if epoch >= previous.browser_epoch:
                self._save(
                    task_id,
                    replace(
                        previous,
                        browser_epoch=epoch,
                        browser_stopped=True,
                        browser_lease_until=0,
                        browser_released=False,
                    ),
                )
                return True
            return False
        if previous is None or epoch >= previous.epoch:
            keep_browser = previous is not None and previous.browser_epoch > epoch
            self._save(
                task_id,
                _Lease(
                    epoch=epoch,
                    stopped=True,
                    deleted=previous.deleted if previous else False,
                    lease_until=0,
                    released=False,
                    browser_epoch=previous.browser_epoch if keep_browser else epoch,
                    browser_stopped=previous.browser_stopped if keep_browser else True,
                    browser_lease_until=previous.browser_lease_until if keep_browser else 0,
                    browser_released=previous.browser_released if keep_browser else False,
                ),
            )
            return True
        return False

    @_one_at_a_time
    def delete(self, task_id: str, epoch: int) -> None:
        previous = self._load(task_id)
        if previous and epoch < previous.epoch:
            raise RepTookOver("A newer execution owns this task; cleanup was refused.")
        browser_epoch = max(epoch, previous.browser_epoch) if previous else epoch
        self._save(task_id, _Lease(epoch, True, True, 0, False, browser_epoch, True, 0, False))

    def deleted(self, task_id: str) -> bool:
        file = self._path(task_id)
        return bool(json.loads(file.read_text()).get("deleted")) if file.exists() else False

    def stopped(self, task_id: str) -> bool:
        previous = self._load(task_id)
        return previous is not None and previous.stopped

    def validate(self, task_id: str | None, epoch: int | None, *, browser: bool = False) -> None:
        self._available()
        if task_id is None:
            return
        previous = self._load(task_id)
        if previous is None:
            if epoch is not None:
                raise RepTookOver("Claim this task execution before asking it to act.")
            return
        slot_epoch, slot_stopped, _, _ = previous.slot(browser=browser)
        if (
            previous.deleted
            or (slot_epoch, slot_stopped) != (epoch, False)
            or not previous.slot_active(browser=browser)
        ):
            raise RepTookOver("This task execution was superseded or stopped.")

    def validate_parked(self, task_id: str | None, *, sending: bool) -> None:
        """The user decides a page its task parked while that task waits for them, so no live
        lease is asked for. A deleted task's page is gone, and a stopped task's is never sent
        (it may still be shown to the user, or let go of)."""
        self._available()
        if task_id is None:
            return
        if self.deleted(task_id):
            raise RepTookOver("This task was deleted, so its page is gone.")
        previous = self._load(task_id)
        if sending and previous is not None and previous.browser_stopped:
            raise RepTookOver("This task was stopped, so its page wasn't sent.")

    def validate_artifact(self, task_id: str | None, epoch: int | None) -> None:
        """Authenticated read/immutable publication retains Stop; it never renews execution.
        Only an older execution is superseded, or a deleted task's."""
        self._available()
        if task_id is None:
            return
        previous = self._load(task_id)
        if previous and (previous.deleted or epoch is None or epoch < previous.epoch):
            raise RepTookOver("This artifact belongs to a deleted or superseded task execution.")

    def validate_retained(self, task_id: str | None, _epoch: int | None = None) -> None:
        if task_id is None or self.deleted(task_id):
            raise RepTookOver("Choose a retained recording from an existing task.")

    def artifact_epoch(self, task_id: str) -> int | None:
        previous = self._load(task_id)
        return previous.epoch if previous else None

    def active(self, task_id: str | None) -> bool:
        """A live engine lease pins its browser across model/API gaps, until release."""
        if task_id is None or not self._path(task_id).exists():
            return False
        record = self._load(task_id)
        return record is not None and (
            record.slot_active(browser=False) or record.slot_active(browser=True)
        )

    @_one_at_a_time
    def release(self, task_id: str | None) -> None:
        if task_id and (previous := self._load(task_id)):
            if previous.browser_epoch > previous.epoch:
                updated = replace(previous, browser_lease_until=0, browser_released=True)
            else:
                updated = replace(
                    previous,
                    lease_until=0,
                    released=True,
                    browser_lease_until=0,
                    browser_released=True,
                )
            self._save(task_id, updated)

    @_one_at_a_time
    def restore_execution(self, task_id: str, epoch: int, *, active: bool) -> bool:
        """Adopt current recovery authority atomically; an equal/newer Stop or deletion wins.

        Waiting work advances only its retained-artifact fence, without an execution lease.
        """
        if active:
            self._available()
        previous = self._load(task_id)
        if previous and (
            previous.deleted
            or epoch < previous.epoch
            or epoch == previous.epoch
            and previous.stopped
        ):
            return False
        until = time.time() + 90 if active else 0
        keep_browser = previous is not None and previous.browser_epoch > epoch
        self._save(
            task_id,
            _Lease(
                epoch=epoch,
                stopped=False,
                deleted=False,
                lease_until=until,
                released=not active,
                browser_epoch=previous.browser_epoch if keep_browser else epoch,
                browser_stopped=previous.browser_stopped if keep_browser else False,
                browser_lease_until=previous.browser_lease_until if keep_browser else until,
                browser_released=previous.browser_released if keep_browser else not active,
            ),
        )
        return True

    @_one_at_a_time
    def restore_authority(
        self, task_id: str, epoch: int, *, stopped: bool, deleted: bool = False
    ) -> None:
        """Verified recovery installs current authority without activating an execution lease."""
        previous = self._load(task_id)
        if previous and epoch < previous.epoch or self.deleted(task_id) and not stopped:
            raise RepTookOver(
                "The restored task authority conflicts with a newer deletion or epoch."
            )
        ended = stopped or deleted
        self._save(
            task_id,
            _Lease(
                epoch,
                ended,
                deleted or self.deleted(task_id),
                0,
                True,
                epoch,
                ended,
                0,
                True,
            ),
        )

    @_one_at_a_time
    def renew(self, task_id: str, epoch: int, *, browser_only: bool = False) -> None:
        self.validate(task_id, epoch, browser=browser_only)
        if previous := self._load(task_id):
            until = time.time() + 90
            if browser_only:
                updated = replace(previous, browser_lease_until=until, browser_released=False)
            elif previous.browser_epoch == epoch and not previous.browser_stopped:
                updated = replace(
                    previous,
                    lease_until=until,
                    released=False,
                    browser_lease_until=until,
                    browser_released=False,
                )
            else:
                updated = replace(previous, lease_until=until, released=False)
            self._save(task_id, updated)

    def fence(self, task_id: str | None) -> int:
        record = self._load(task_id) if task_id else None
        return record.browser_epoch * 2 + int(record.browser_stopped) if record else 0

    def _load(self, task_id: str) -> _Lease | None:
        file = self._path(task_id)
        if not file.exists():
            return None
        try:
            record = json.loads(file.read_text())
            epoch = int(record["epoch"])
            stopped = bool(record["stopped"])
            lease_until = float(record.get("lease_until", 0))
            released = bool(record.get("released", False))
            return _Lease(
                epoch=epoch,
                stopped=stopped,
                deleted=bool(record.get("deleted", False)),
                lease_until=lease_until,
                released=released,
                browser_epoch=int(record.get("browser_epoch", epoch)),
                browser_stopped=bool(record.get("browser_stopped", stopped)),
                browser_lease_until=float(record.get("browser_lease_until", lease_until)),
                browser_released=bool(record.get("browser_released", released)),
            )
        except (ValueError, KeyError, OSError):
            raise RepTookOver("This task's execution fence cannot be verified.") from None

    @_one_at_a_time
    def _save(self, task_id: str, lease: _Lease) -> None:
        file = self._path(task_id)
        temporary = file.with_suffix(".tmp")
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(
                {
                    "task_id": task_id,
                    "epoch": lease.epoch,
                    "stopped": lease.stopped,
                    "deleted": lease.deleted,
                    "lease_until": lease.lease_until,
                    "released": lease.released,
                    "browser_epoch": lease.browser_epoch,
                    "browser_stopped": lease.browser_stopped,
                    "browser_lease_until": lease.browser_lease_until,
                    "browser_released": lease.browser_released,
                },
                stream,
            )
            stream.flush()
            os.fsync(stream.fileno())
        temporary.replace(file)

    def _path(self, task_id: str) -> Path:
        return self._folder / (task_digest(task_id) + ".json")
