"""Every tool a bundled skill names is one Atlas has under that name, never an old one
(`atlas.tool_names`)."""

from atlas.skills import catalog
from atlas.tool_names import OLD_TOOL_NAMES
from atlas.tools.registry import registered_names


def _unknown(required: tuple[str, ...]) -> list[str]:
    return [name for name in required if name not in registered_names() | set(OLD_TOOL_NAMES)]


def test_every_tool_a_bundled_skill_requires_is_one_atlas_has() -> None:
    bundled = [skill for skill in catalog.catalog() if skill.origin == "bundled"]
    requiring = [skill for skill in bundled if skill.requires_tools]

    assert requiring
    assert {s.name: unknown for s in requiring if (unknown := _unknown(s.requires_tools))} == {}
    assert {s.name: [n for n in s.requires_tools if n in OLD_TOOL_NAMES] for s in requiring} == {
        s.name: [] for s in requiring
    }
