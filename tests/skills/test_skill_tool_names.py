"""Every tool a bundled skill names is one Atlas has under that name, never an old one
(`atlas.tool_names`), and user-facing skill and template descriptions stay free of internal tool
names."""

import re

from atlas.marketplace_templates import load_catalog, load_template
from atlas.skills import catalog
from atlas.tool_names import OLD_TOOL_NAMES
from atlas.tools.registry import registered_names
from atlas.tools.skill_guides import skill_classification

_CAMEL_TOOL = re.compile(r"^(?:[A-Z][a-z0-9]+){2,}$")
_USER_FACING_KINDS = frozenset({"personal", "builtin", "template", "connector"})


def _unknown(required: tuple[str, ...]) -> list[str]:
    return [name for name in required if name not in registered_names() | set(OLD_TOOL_NAMES)]


def _camel_tool_pattern() -> re.Pattern[str]:
    camel_tools = sorted(name for name in registered_names() if _CAMEL_TOOL.match(name))
    assert camel_tools
    return re.compile(r"\b(" + "|".join(re.escape(name) for name in camel_tools) + r")\b")


def test_every_tool_a_bundled_skill_requires_is_one_atlas_has() -> None:
    bundled = [skill for skill in catalog.catalog() if skill.origin == "bundled"]
    requiring = [skill for skill in bundled if skill.requires_tools]

    assert requiring
    assert {s.name: unknown for s in requiring if (unknown := _unknown(s.requires_tools))} == {}
    assert {s.name: [n for n in s.requires_tools if n in OLD_TOOL_NAMES] for s in requiring} == {
        s.name: [] for s in requiring
    }


def test_user_facing_bundled_skill_descriptions_do_not_leak_internal_tool_names() -> None:
    tool_pattern = _camel_tool_pattern()

    user_facing = [
        skill
        for skill in catalog.catalog()
        if skill.origin == "bundled"
        and skill_classification(
            skill.name, origin=skill.origin, subagent_only=skill.subagent_only
        )[0]
        in _USER_FACING_KINDS
    ]
    assert user_facing

    leaks = {
        skill.name: sorted(set(tool_pattern.findall(skill.description)))
        for skill in user_facing
        if tool_pattern.search(skill.description)
    }
    assert leaks == {}


def test_marketplace_template_skill_and_routine_descriptions_do_not_leak_tool_names() -> None:
    tool_pattern = _camel_tool_pattern()
    templates = load_catalog().templates
    assert templates

    leaks: dict[str, list[str]] = {}
    for summary in templates:
        detail = load_template(summary.slug)
        assert detail is not None
        for skill in detail.skills:
            found = sorted(set(tool_pattern.findall(skill.description)))
            if found:
                leaks[f"{summary.slug}:skill:{skill.slug}"] = found
        for routine in detail.routines:
            found = sorted(set(tool_pattern.findall(routine.description)))
            if found:
                leaks[f"{summary.slug}:routine:{routine.slug or routine.name}"] = found
    assert leaks == {}
