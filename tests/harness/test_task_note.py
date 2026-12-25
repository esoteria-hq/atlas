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


def test_skill_changes_omits_unchanged_delta_already_sent_in_history_and_reemits_on_change() -> (
    None
):
    from atlas.source_evidence import ContextNote
    from atlas.store.sessions import Message, StoredNote

    frozen = "# Skills\n- account-research: Research companies\n"
    first = skill_changes(LIVE, frozen, [Message("user", "Turn 1")])
    assert first == f"{SKILLS_CHANGED}\n- proposal: Write a proposal, with current pricing"

    turn1 = Message(
        "user",
        "Turn 1",
        notes=(StoredNote(evidence=ContextNote("", {}, first).evidence_text(), trusted=""),),
    )
    assert skill_changes(LIVE, frozen, [turn1, Message("user", "Turn 2")]) == ""

    updated_live = "[Current available skills]\n" + json.dumps(
        [
            {"name": "account-research", "description": "Research companies"},
            {"name": "proposal", "description": "Write a proposal, with current pricing"},
            {"name": "google-drive", "description": "Read Drive files"},
        ]
    )
    changed = skill_changes(updated_live, frozen, [turn1, Message("user", "Turn 2")])
    assert "- google-drive: Read Drive files" in changed

    # After compaction clears older notes, the current delta is emitted fresh again.
    assert (
        skill_changes(
            LIVE, frozen, [Message("user", "Summary", summary=True), Message("user", "Turn 3")]
        )
        == first
    )
