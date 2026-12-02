"""The rules every run on the main instructions reads say Grok Bot's line on made-up facts and
names (its system prompt, line 45, ~/code/grok-re/system-prompt/latest-ce1748b/system-prompt.md)."""

from tests.harness.test_prompt import RULES, prompt, section


def test_the_rules_never_invent_a_fact_or_a_persons_name_as_grok_bot_says() -> None:
    # Grok Bot's system prompt, line 45 (~/code/grok-re/system-prompt/latest-ce1748b): an address
    # is no name, so a run on the main instructions (first discovery's drafts) writes the handle.
    rules = section(prompt(), RULES)

    assert (
        "Never invent numbers, quotes, citations, sources, or other facts you didn't get from a "
        "real tool, file, or source." in rules
    )
    assert "write the handle unless a source gave you the name" in rules
