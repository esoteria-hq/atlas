"""Request-scoped terminal connection problems, independent of transport and tool layers."""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

_observed: ContextVar[list[dict[str, Any]] | None] = ContextVar("connection_problems", default=None)


@contextmanager
def capture_problems() -> Generator[list[dict[str, Any]]]:
    """Collect terminal classifications without coupling the caller to a provider client."""
    problems: list[dict[str, Any]] = []
    token = _observed.set(problems)
    try:
        yield problems
    finally:
        _observed.reset(token)


def record_problem(problem: dict[str, Any]) -> None:
    """Record a terminal problem only within the current call's collection context."""
    problems = _observed.get()
    if problems is not None:
        problems.append(problem)
