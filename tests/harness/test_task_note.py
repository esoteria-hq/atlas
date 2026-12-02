"""The skills changed since a chat began: one line per new or changed skill, as the frozen prompt
lists its skills."""

import json

from atlas.harness.task_note import SKILLS_CHANGED, skill_changes

LIVE = "[Current available skills]\n" + json.dumps(
    [
        {"name": "account-research", "description": "Research companies"},
        {"name": "proposal", "description": "Write a proposal, with current pricing"},
    ]
)


def test_a_new_or_changed_skill_is_one_line_and_a_removed_one_is_named() -> None:
    frozen = (
        "# Skills\nSkills are step-by-step guides.\n- account-research: Research companies\n"
        "- proposal: Write a proposal\n- campaign: Plan a campaign\n\n# Next\n- other: not a skill"
    )

    assert skill_changes(LIVE, frozen) == (
        f"{SKILLS_CHANGED}\n- proposal: Write a proposal, with current pricing\n"
        "No longer available: campaign"
    )


def test_a_frozen_skills_section_holding_every_live_line_is_unchanged() -> None:
    unchanged = (
        "# Skills\n- account-research: Research companies\n"
        "- proposal: Write a proposal, with current pricing\n"
    )

    assert skill_changes(LIVE, unchanged) == ""
