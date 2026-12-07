"""A revoked request scope must be checked again immediately before reaching an external system."""

from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar


class AuthorityChanged(Exception):
    """Stop, reassignment or a user correction invalidated the previously checked action."""


_before_read: ContextVar[Callable[[], None] | None] = ContextVar(
    "research_before_read", default=None
)


@contextmanager
def guarded(check: Callable[[], None]) -> Generator[None]:
    """Carry dispatch authority through every nested read and retry in one tool call."""
    token = _before_read.set(check)
    try:
        yield
    finally:
        _before_read.reset(token)


def check_research() -> None:
    if check := _before_read.get():
        check()


@contextmanager
def also_guarded(check: Callable[[], None]) -> Generator[None]:
    """Add a dispatch fence without replacing the enclosing task's authority guard."""
    previous = _before_read.get()

    def combined() -> None:
        if previous is not None:
            previous()
        check()

    with guarded(combined):
        yield
