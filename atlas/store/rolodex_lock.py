"""The Rolodex's one lock: held while one change is checked, written and committed, across the
engine's and the worker's processes, the real Rolodex's and every held copy's alike. Taken again
inside itself it is already held, so a step that must be whole to every reader (a held copy's
changes applied, a forget dropping the held copies) holds it across the changes it makes."""

import fcntl
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

from atlas import paths

# Whether this context holds the lock already. Code inside it is synchronous git and file work,
# so no task or thread started there outlives it carrying the mark.
_HELD: ContextVar[bool] = ContextVar("rolodex_lock_held", default=False)


@contextmanager
def one_change_at_a_time() -> Generator[None]:
    """Held while one change is checked, written and committed, across processes."""
    if _HELD.get():
        yield
        return
    lock = paths.rolodex_lock()
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        mark = _HELD.set(True)
        try:
            yield
        finally:
            _HELD.reset(mark)
            fcntl.flock(file, fcntl.LOCK_UN)
