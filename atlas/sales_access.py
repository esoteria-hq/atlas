"""Server-only exact-review context for newly exposed sales effects; model input cannot set it."""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

_REVIEWED: ContextVar[bool] = ContextVar("reviewed_sales_call", default=False)


def reviewed() -> bool:
    return _REVIEWED.get()


@contextmanager
def exact_review() -> Generator[None]:
    """Enter only after the stored exact action has been approved and revalidated."""
    token = _REVIEWED.set(True)
    try:
        yield
    finally:
        _REVIEWED.reset(token)
