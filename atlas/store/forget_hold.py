"""While Forget everything runs, no new work starts in any process of the profile: Forget
everything holds an OS lock (`holding`), and each door work starts through asks first (`free`):
task pickup, a run the Agent starts at once, a job's claim, and the loops that keep what Forget
everything empties (Your voice's learning). Work that comes meanwhile waits (a run queued ready, a
job still due) and starts once Forget everything lets go. The engine's background loops, which
read across awaits before they keep what they read, are stopped meanwhile instead
(`BackgroundLoops.paused`). The lock is the OS's, let go on a crash, so nothing of the hold
outlasts Forget everything (docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""

import fcntl
import os
import time
from collections.abc import Generator
from contextlib import contextmanager

from atlas import paths

# Seconds Forget everything waits for the lock before it takes it for another Forget everything's:
# work asking whether it may start shares it for an instant, every pass of every process.
PATIENCE = 0.25


class AlreadyHeld(RuntimeError):
    """Another Forget everything holds it."""


def free() -> bool:
    """Whether new work may start: False while Forget everything holds the lock (in any process
    of the profile, this one included). Askers share the lock, so none holds back another, and
    hold it only while they ask."""
    with _locked(fcntl.LOCK_SH, patience=0) as descriptor:
        return descriptor is not None


@contextmanager
def holding() -> Generator[None]:
    """Hold every start of new work while Forget everything runs. Raises
    AlreadyHeld when another Forget everything holds the lock; blocks the event loop at most
    `PATIENCE` seconds, waiting out work that is asking whether it may start."""
    with _locked(fcntl.LOCK_EX, patience=PATIENCE) as descriptor:
        if descriptor is None:
            raise AlreadyHeld("Forget everything is already in progress. Try again shortly.")
        yield


@contextmanager
def _locked(kind: int, *, patience: float) -> Generator[int | None]:
    """The lock file's descriptor with the lock taken, or None when it wasn't within `patience`."""
    path = paths.forget_everything_lock()
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        if not _take(descriptor, kind, patience):
            yield None
            return
        try:
            yield descriptor
        finally:
            fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _take(descriptor: int, kind: int, patience: float) -> bool:
    """Whether the lock was taken within `patience` seconds."""
    # real clock: a time limit on a file lock another process holds
    deadline = time.monotonic() + patience
    while True:
        try:
            fcntl.flock(descriptor, kind | fcntl.LOCK_NB)
        except BlockingIOError:
            # real clock: a time limit on a file lock another process holds
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.002)  # noqa: TID251 - waits on a file lock another process holds
        else:
            return True
