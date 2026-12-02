"""An amount in whole units is money only when it is a finite number: anything else raises
ArithmeticError, which every reader of an amount catches."""

import pytest

from atlas.integrations import money


def test_an_amount_in_whole_units_becomes_minor_units() -> None:
    assert money.from_major("42.5", "USD")["amount_minor"] == 4250


@pytest.mark.parametrize("value", ["NaN", "sNaN", "-nan", "Infinity", "-inf", "twelve", "None"])
def test_an_amount_that_is_no_finite_number_raises_arithmetic_error(value: str) -> None:
    with pytest.raises(ArithmeticError):
        money.from_major(value, "USD")
