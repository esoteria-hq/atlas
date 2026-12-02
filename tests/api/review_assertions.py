"""Prepared actions survive independently advancing financial research annotations."""

from typing import Any


def assert_prepared_reviews(actual: list[dict[str, Any]], expected: list[dict[str, Any]]) -> None:
    """Compare every action field and authored financial revision, allowing research to advance."""
    assert [_authored(card) for card in actual] == [_authored(card) for card in expected]


def _authored(card: dict[str, Any]) -> dict[str, Any]:
    fields = dict(card)
    if financial := fields.get("financial"):
        fields["financial"] = {key: financial[key] for key in ("revision", "eligible")}
    return fields
