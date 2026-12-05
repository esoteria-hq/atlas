"""While Forget everything runs, no new work starts in any process of the profile
(docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""

import time
from collections.abc import Generator
from contextlib import contextmanager

from atlas import paths
from atlas.file_locks import LockFile, Mode

# Seconds Forget everything waits for the lock before it takes it for another Forget everything's.
PATIENCE = 0.25


class AlreadyHeld(RuntimeError): ...


def free() -> bool:
    """False while Forget everything holds the lock in any process of the profile; askers share
    the lock and hold it only while they ask."""
    with _locked("shared", patience=0) as taken:
        return taken


@contextmanager
def holding() -> Generator[None]:
    """Raises AlreadyHeld when another Forget everything holds the lock; blocks the event loop at
    most `PATIENCE` seconds."""
    with _locked("exclusive", patience=PATIENCE) as taken:
        if not taken:
            raise AlreadyHeld("Forget everything is already in progress. Try again shortly.")
        yield


@contextmanager
def _locked(mode: Mode, *, patience: float) -> Generator[bool]:
    path = paths.forget_everything_lock()
    path.parent.mkdir(parents=True, exist_ok=True)
    with LockFile(path) as lock:
        yield _take(lock, mode, patience)


def _take(lock: LockFile, mode: Mode, patience: float) -> bool:
    # real clock: a time limit on a file lock another process holds
    deadline = time.monotonic() + patience
    while not lock.take(mode, wait=False):
        # real clock: a time limit on a file lock another process holds
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.002)  # noqa: TID251 - waits on a file lock another process holds
    return True
