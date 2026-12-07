"""The Rolodex's one lock, across the engine's and the worker's processes."""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

from atlas import file_locks, paths

_HELD: ContextVar[bool] = ContextVar("rolodex_lock_held", default=False)


@contextmanager
def one_change_at_a_time() -> Generator[None]:
    """Held while one change is checked, written and committed; taken again inside, it is held."""
    if _HELD.get():
        yield
        return
    lock = paths.rolodex_lock()
    lock.parent.mkdir(parents=True, exist_ok=True)
    with file_locks.held(lock):
        mark = _HELD.set(True)
        try:
            yield
        finally:
            _HELD.reset(mark)
