"""The rules every run on the main instructions reads say the line on made-up facts and names."""

from tests.harness.test_prompt import RULES, prompt, section


def test_the_rules_never_invent_a_fact_or_a_persons_name() -> None:
    # An address is no name, so a run on the main instructions (first discovery's drafts) writes
    # the handle.
    rules = section(prompt(), RULES)

    assert (
        "Never invent numbers, quotes, citations, sources, or other facts you didn't get from a "
        "real tool, file, or source." in rules
    )
    assert "write the handle unless a source gave you the name" in rules
