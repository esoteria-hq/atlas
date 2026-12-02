"""The money check's instructions as its run gets them: its run section, the shared rules, then its
research role, and the settled rulings it classifies a card's money by."""

from tests.harness.test_prompt import RULES, headings, prompt, section


def test_the_financial_evaluator_reads_the_same_rules_after_its_identity() -> None:
    text = prompt("financial", zone=None)

    # Grok Bot's routine-run layout: the run first, then the rules and the role.
    assert headings(text)[:3] == ["# Financial run", RULES, "# Financial research"]
    run = section(text, "# Financial run")
    assert "You never carry out the card's work, change the user's records, or send" in run
    assert "End by recording your assessment with SubmitFinancialFindings" in run
    assert "SubmitFinancialFindings" not in section(
        prompt("financial", zone=None, without={"SubmitFinancialFindings"}), "# Financial run"
    )
    assert "# Mandatory policy" not in text


def test_the_financial_evaluator_classifies_by_the_settled_money_rulings() -> None:
    category = section(prompt("financial", zone=None), "# Category")

    for ruling in (
        "Borrowed or invested money (a loan, a grant, an investment) is Answer",
        "never counted as made",
        "Time saved, a hire avoided among it, is Answer and never money",
        "Tax credits and rebates are Save",
        "A discount given to win a deal counts at the net amount",
        "Grow for the increase and Save for the base when the renewal was at risk",
        "a supplier discount won and a fee or penalty avoided are Save",
        "Billing that was missed, once found, is Grow",
        # A possible $70,000 pilot read as Answer in 1 run of 10 (ESO-280): "possible future
        # revenue, not money gained". Saying only Grow then read the Acme renewal nudge as Grow,
        # 3 runs of 3: the deal's book decides, as the glossary's Grow / Save says.
        "Work toward a possible sale (a reply, discovery questions, a proposal, a follow-up) "
        "takes the category of the deal it moves forward",
        "Grow for new business, Save for keeping a customer (a renewal, an expansion, or a deal "
        "with a customer won before)",
        "nothing agreed, signed or paid yet makes its money potential, its goal still active,"
        " never Answer",
    ):
        assert ruling in category, ruling
    assert "is Grow for the deal it moves forward" not in category
    assert "$" not in category
