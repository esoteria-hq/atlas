"""The coding skills Atlas's coding agent works with (`coding_agent/skills/`): each is a skill
OpenCode 1.19.5 loads (a `SKILL.md` whose frontmatter it accepts), says where its text came from
and under what licence, and names only tools OpenCode has; the folder is where the job's OpenCode
config looks once a release is installed."""

import json
import re
from pathlib import Path

from cloud_computer import opencode

PROJECT = Path(__file__).parent.parent
FOLDER = PROJECT / "coding_agent" / "skills"
SKILLS = {
    "code-review",
    "fix-ci",
    "fix-merge-conflicts",
    "simplify-code",
    "spike",
    "systematic-debugging",
    "test-driven-development",
}
# OpenCode's rule for a skill's name (its docs, "Validate names").
NAME = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# Tools of the agents the text was taken from, which OpenCode doesn't have.
OTHER_AGENTS_TOOLS = (
    "delegate_task",
    "execute_code",
    "search_files",
    "read_file",
    "write_file",
    "web_search",
    "web_extract",
    "control-cli",
    "control-ui",
    "subagent-driven-development",
)


def _frontmatter(text: str) -> dict[str, str]:
    """`name` plain and `description` as a double-quoted string: YAML that OpenCode's parser reads
    the same way, whatever the description holds."""
    assert text.startswith("---\n")
    block, _, body = text[4:].partition("\n---\n")
    assert body.strip()
    fields = dict(line.split(": ", 1) for line in block.splitlines())
    assert set(fields) == {"name", "description"}
    return {"name": fields["name"], "description": json.loads(fields["description"])}


def test_each_coding_skill_is_one_opencode_loads() -> None:
    folders = {path.parent.name: path for path in FOLDER.glob("*/SKILL.md")}

    assert set(folders) == SKILLS
    for name, path in folders.items():
        fields = _frontmatter(path.read_text())
        assert fields["name"] == name and NAME.match(name) and len(name) <= 64
        assert 1 <= len(fields["description"]) <= 1024


def test_each_coding_skill_says_where_its_text_came_from() -> None:
    for name in SKILLS:
        provenance = (FOLDER / name / "PROVENANCE.md").read_text()

        assert "MIT License" in provenance, name
        assert "https://github.com/" in provenance, name


def test_no_coding_skill_names_another_agents_tools() -> None:
    for name in SKILLS:
        text = (FOLDER / name / "SKILL.md").read_text()

        assert [tool for tool in OTHER_AGENTS_TOOLS if tool in text] == [], name


def test_a_job_looks_for_the_skills_where_the_release_installs_them() -> None:
    assert opencode.SKILLS.relative_to(opencode.RELEASE) == FOLDER.relative_to(PROJECT)
    assert opencode.BINARY.is_relative_to(opencode.RELEASE)
