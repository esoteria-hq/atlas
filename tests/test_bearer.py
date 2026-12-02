"""What the profile reads of the gateway's own headers beside the bearer."""

import pytest

from atlas.bearer import PLAN_HEADER, named_plan


@pytest.mark.parametrize(
    ("said", "read"),
    [("atlas-key", "atlas-key"), ("own-key", "own-key"), ("free", None), ("", None)],
)
def test_the_plan_the_gateway_named_is_read_and_anything_else_is_none(
    said: str, read: str | None
) -> None:
    assert named_plan({PLAN_HEADER: said}) == read


def test_no_plan_header_names_no_plan() -> None:
    assert named_plan({}) is None
