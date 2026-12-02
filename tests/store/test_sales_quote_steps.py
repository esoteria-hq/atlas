"""The store reads a quote's lookups as the Quote card counts them: the same steps look things up,
and the same ones count what a search found."""

from atlas.approvals.sales_quotes import STEPS
from atlas.store import sales_quotes


def test_the_store_counts_each_step_as_the_quote_card_does() -> None:
    assert {step for step, each in STEPS.items() if each.searches} == sales_quotes.SEARCHES
    assert {
        step for step, each in STEPS.items() if each.unit and not each.checked
    } == sales_quotes.LOOKUPS
