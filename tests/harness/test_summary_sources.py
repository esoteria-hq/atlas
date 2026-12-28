"""Tests for summary_sources.sample budget termination and index-based selection."""

import pytest

from atlas.harness.summary_sources import sample


@pytest.mark.parametrize("budget", [1000, 1001, 400, 300, 100, 0, -50])
def test_sample_terminates_without_zero_division_or_recursion_error(budget: int) -> None:
    records = [f"record-{i}: " + ("x" * 240) for i in range(10)]

    result = sample(records, budget)

    if budget <= 0:
        assert result == ""
    else:
        assert result
        assert len(result) <= budget


def test_sample_handles_single_and_two_long_records_under_tight_budget() -> None:
    single = sample(["a" * 300], 100)
    assert single and len(single) <= 100
    assert "Some records omitted" not in single

    pair = sample(["first " + "a" * 300, "last " + "b" * 300], 300)
    assert pair and len(pair) <= 300
    assert "last " in pair


def test_sample_keeps_first_and_last_records_by_index_even_when_identical() -> None:
    duplicate = "same " + ("z" * 240)
    records = [duplicate] * 10

    result = sample(records, 1000)

    assert "Some records omitted" in result
    assert result.count("same") == 4
    assert len(result) <= 1000
