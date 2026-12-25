"""The Rolodex's one lock, across the engine's and the worker's processes."""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

from atlas import file_locks, paths

_HELD: ContextVar[bool] = ContextVar("rolodex_lock_held", default=False)


class ChangeGoing(RuntimeError):
    """The Rolodex is being changed, and the asker wouldn't wait."""


@contextmanager
def one_change_at_a_time(*, wait: bool = True) -> Generator[None]:
    """Held while one change is checked, written and committed; taken again inside, it is held.
    Without `wait` it raises `ChangeGoing` while another holds it."""
    if _HELD.get():
        yield
        return
    lock = paths.rolodex_lock()
    lock.parent.mkdir(parents=True, exist_ok=True)
    with file_locks.LockFile(lock) as held:
        if not held.take(wait=wait):
            raise ChangeGoing("The Rolodex is being changed.")
        mark = _HELD.set(True)
        try:
            yield
        finally:
            _HELD.reset(mark)
