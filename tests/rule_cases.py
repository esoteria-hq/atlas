"""Parametrized cases grouped by the rule they show, each case's id the rule's name."""

from collections.abc import Sequence
from typing import Protocol, cast

import pytest


class Case(Protocol):
    """A `pytest.param`, read for the test's arguments."""

    @property
    def values(self) -> Sequence[object]: ...


def rule_cases(rule: str, *cases: object) -> list[Case]:
    """Each of `cases` as a `pytest.param` with the id `rule`: a tuple gives the test its
    arguments, anything else its one argument."""
    return [
        pytest.param(
            *(cast(tuple[object, ...], case) if isinstance(case, tuple) else (case,)), id=rule
        )
        for case in cases
    ]
