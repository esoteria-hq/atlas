"""A deal's new amount said again in its page's words, spelled as the page spelled the old one;
a count, a date or a link that happens to match stays (live 2026-11-07 Acme's Deals read $30,000
while its words still said "for US$40,000")."""

import pytest

from atlas.store.rolodex_figures import respelled


@pytest.mark.parametrize(
    ("words", "was", "now", "currency", "reads"),
    [
        ("The pilot is for US$40,000.", 40000, 30000, None, "The pilot is for US$30,000."),
        (
            "A $40k pilot, 40000 USD in all.",
            40000,
            32500,
            None,
            "A $32.5k pilot, 32500 USD in all.",
        ),
        ("Priced at $40,000.00 a year.", 40000, 30000.5, None, "Priced at $30,000.50 a year."),
        ("Acme has 40,000 staff; see [40000](raw/40000.md).", 40000, 30000, None, None),
        (
            "Signed on 2026-11-13 for $40,000.",
            40000,
            30000,
            None,
            "Signed on 2026-11-13 for $30,000.",
        ),
        ("For US$40,000 and 40000 USD.", 40000, 30000, "EUR", "For 30,000 EUR and 30,000 EUR."),
        # Audit 2026-11-16 (issue 09): a figure written the European way is read as one, a float
        # amount is written without a stray ".0", and cents the page's spelling lacks are kept.
        ("Priced at €40.000,00 a year.", 40000, 45000, None, "Priced at €45.000,00 a year."),
        ("Priced at €40.000,00 a year.", 40, 45, None, None),
        ("For US$40,000.", 40000.0, 30000.0, "EUR", "For 30,000 EUR."),
        ("The pilot is $40,000.", 40000, 30500.5, None, "The pilot is $30,500.50."),
        # A quote is what someone said, so it keeps their figure.
        (
            "She wrote “we can do $40k” of the US$40,000.",
            40000,
            30000,
            None,
            "She wrote “we can do $40k” of the US$30,000.",
        ),
    ],
)
def test_a_new_amount_reads_in_the_pages_words_where_they_state_the_old_one_as_money(
    words: str, was: float, now: float, currency: str | None, reads: str | None
) -> None:
    assert respelled(words, was, now, currency) == (reads or words)


def test_a_count_said_in_thousands_is_not_a_sum_of_money() -> None:
    # Audit 2026-11-16 (issue 09): "They have 40k seats" read "45k seats".
    words = "They have 40k seats and a $40k pilot, 40k EUR in all."

    assert respelled(words, 40000, 45000) == "They have 40k seats and a $45k pilot, 45k EUR in all."


@pytest.mark.parametrize(
    ("words", "reads"),
    [
        # The deal's amount said in thousands with no currency is still its amount (live
        # 2026-11-07, K case 6: "40k at Proposal" stayed after "it's worth 30k").
        ("The pilot is 40k at Proposal.", "The pilot is 45k at Proposal."),
        ("A 40k pilot, 40000 USD in all.", "A 45k pilot, 45000 USD in all."),
        ("The pilot is 40k.", "The pilot is 45k."),
        ("Worth 40k a year, 40k ARR.", "Worth 45k a year, 45k ARR."),
        ("A 40k euros pilot.", "A 45k euros pilot."),
        # A figure a unit word follows counts something, however it is spelled.
        ("They send 40k emails a month to 40k users and 40k staff.", None),
        # Three capitals that name no currency make no sum of money.
        ("PO 40000 IBM units; ARR 40000; 40000 SKU lines.", None),
    ],
)
def test_a_sum_is_told_from_a_count_by_what_the_line_says_beside_it(
    words: str, reads: str | None
) -> None:
    assert respelled(words, 40000, 45000) == (reads or words)
