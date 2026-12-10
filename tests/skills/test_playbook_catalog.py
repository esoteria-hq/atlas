"""PlaybookSpec frontmatter parsing, validation, and Skill.view compatibility."""

from pathlib import Path

import pytest

from atlas.skills import catalog


def test_parse_valid_playbook_frontmatter_and_catalog_loads_spec(tmp_path: Path) -> None:
    folder = tmp_path / "playbook-demo"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        "---\n"
        "name: playbook-demo\n"
        "description: Demo adoptable playbook.\n"
        "include_tools:\n"
        "  - UpdateOpenItems\n"
        "  - SearchRolodex\n"
        "playbook:\n"
        '  default_schedule: "0 9 * * 1-5"\n'
        "  needs:\n"
        "    - web\n"
        "  preferences:\n"
        "    - targets\n"
        "    - cadence\n"
        "  never:\n"
        "    - Never send external emails without approval\n"
        "  getting_started: Run a 60-second scan before turning on the schedule.\n"
        "---\n\n"
        "# Demo Playbook\n\n"
        "Check the configured targets.\n",
        encoding="utf-8",
    )

    skills = catalog.catalog(extra_roots=[("test", tmp_path)])
    demo = next(s for s in skills if s.name == "playbook-demo")

    assert demo.problem is None
    assert demo.include_tools == ("UpdateOpenItems", "SearchRolodex")
    assert demo.playbook == catalog.PlaybookSpec(
        default_schedule="0 9 * * 1-5",
        needs=("web",),
        preferences=("targets", "cadence"),
        never=("Never send external emails without approval",),
        getting_started="Run a 60-second scan before turning on the schedule.",
        starts_enabled=False,
    )
    assert "playbook" not in demo.view()


def test_non_playbook_skill_keeps_none_playbook_and_unchanged_view(tmp_path: Path) -> None:
    folder = tmp_path / "plain-skill"
    folder.mkdir()
    (folder / "SKILL.md").write_text(
        "---\n"
        "name: plain-skill\n"
        "description: Plain skill without playbook section.\n"
        "---\n\n"
        "Body.\n",
        encoding="utf-8",
    )

    skills = catalog.catalog(extra_roots=[("test", tmp_path)])
    plain = next(s for s in skills if s.name == "plain-skill")

    assert plain.problem is None
    assert plain.playbook is None
    assert set(plain.view()) == {
        "id",
        "name",
        "description",
        "origin",
        "version",
        "enabled",
        "problem",
    }


@pytest.mark.parametrize(
    ("playbook_yaml", "match"),
    [
        ("playbook: not-a-mapping", "mapping"),
        ("playbook:\n  unknown_field: true", "unknown"),
        ("playbook:\n  default_schedule: 123", "default_schedule"),
        ("playbook:\n  needs: web", "needs"),
        ("playbook:\n  preferences:\n    - 42", "preferences"),
        ("playbook:\n  never:\n    - ''", "never"),
        ("playbook:\n  getting_started: ['a']", "getting_started"),
        ("playbook:\n  starts_enabled: 'yes'", "starts_enabled"),
    ],
)
def test_parse_rejects_malformed_playbook_frontmatter(playbook_yaml: str, match: str) -> None:
    content = f"---\nname: bad\ndescription: Bad playbook.\n{playbook_yaml}\n---\n\nBody.\n"
    with pytest.raises(ValueError, match=match):
        catalog.parse(content)
