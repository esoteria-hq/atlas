"""A paid purchase's receipt names the order number only as its confirmation page says it, after
a label; words that merely mention the order name none, so no order number is ever made up."""

import pytest

from atlas.approvals.purchases import order_named


@pytest.mark.parametrize(
    ("words", "order"),
    [
        ("Thanks for your order!\nOrder number: GNG-20931\n[3] View receipt", "GNG-20931"),
        ("Your order #A1B2C3 is on its way.", "A1B2C3"),
        ("Order No. 4471-22 confirmed", "4471-22"),
        ("Order ID 900321", "900321"),
    ],
)
def test_the_order_number_after_its_label(words: str, order: str) -> None:
    assert order_named(words) == order


@pytest.mark.parametrize(
    "words",
    [
        "Order confirmed. Thanks for your purchase!",
        "Your order total was $399.00",
        "Total $399.00\n[7] Pay now",
        "",
    ],
)
def test_words_naming_no_order_number_give_none(words: str) -> None:
    assert order_named(words) is None
