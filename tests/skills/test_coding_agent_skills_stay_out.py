"""The coding skills given to Atlas's coding agent (`cloud_computer/coding_agent/skills/`) are
never Atlas's own."""

from pathlib import Path

from atlas.skills import catalog

CODING_SKILLS = Path(__file__).resolve().parents[2] / "cloud_computer" / "coding_agent" / "skills"


def test_atlas_lists_none_of_its_coding_agents_skills() -> None:
    coding = {path.parent.name for path in CODING_SKILLS.glob("*/SKILL.md")}
    listed = catalog.catalog()

    assert coding
    assert sorted(coding & {skill.name for skill in listed}) == []
    assert [s.id for s in listed if s.directory.resolve().is_relative_to(CODING_SKILLS)] == []
