"""An added line in a tracked file never points into `.scratch/`, which git ignores."""

from scratch_links import problems


def test_an_added_pointer_into_scratch_is_refused_with_the_fix() -> None:
    found = problems({"atlas/api/rounds.py": [(12, "# Why: .scratch/rounds/spec.md, decision 3")]})

    assert len(found) == 1
    assert found[0].startswith("atlas/api/rounds.py:12: ")
    assert "docs/adr/" in found[0] and "docs/specs/" in found[0]


def test_skills_and_the_issue_tracker_may_name_where_local_notes_go() -> None:
    lines = [(3, "write one file per ticket under .scratch/<feature>/issues/")]

    assert problems({".claude/skills/to-tickets/SKILL.md": lines}) == []
    assert problems({"docs/agents/issue-tracker.md": lines}) == []
    assert problems({".gitignore": [(47, ".scratch/")]}) == []


def test_a_line_that_names_no_scratch_note_passes() -> None:
    assert problems({"atlas/api/rounds.py": [(1, "# scratch space for the rounds")]}) == []


def test_naming_the_folder_itself_is_no_pointer() -> None:
    assert problems({"scripts/a.py": [(4, "A local note in `.scratch/` never counts.")]}) == []
