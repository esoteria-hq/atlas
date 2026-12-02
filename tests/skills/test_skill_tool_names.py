"""Every tool a bundled skill names is one Atlas has under that name
(.scratch/atlas-harness-v2/issues/13-tool-names-inside-skills-rewritten.md): no skill names a tool
by an old name (`atlas.tool_names`), which `scripts/rewrite_skill_tool_names.py` rewrites, and
every tool a skill requires is registered, or an old name of one."""

from atlas.skills import catalog
from atlas.tool_names import OLD_TOOL_NAMES
from atlas.tools.registry import registered_names
from scripts.rewrite_skill_tool_names import ROOT, SKILLS, old_names_in, rewritten, skill_files


def _unknown(required: tuple[str, ...]) -> list[str]:
    """The tools in `required` Atlas has under no name, now or old."""
    return [name for name in required if name not in registered_names() | set(OLD_TOOL_NAMES)]


def test_no_bundled_skill_names_a_tool_by_an_old_name() -> None:
    named = {
        path: names
        for path in skill_files()
        if (names := old_names_in((ROOT / path).read_text(), path.removeprefix(SKILLS)))
    }

    assert named == {}, "Run scripts/rewrite_skill_tool_names.py, then read what it changed."


def test_every_tool_a_bundled_skill_requires_is_one_atlas_has() -> None:
    bundled = [skill for skill in catalog.catalog() if skill.origin == "bundled"]
    requiring = [skill for skill in bundled if skill.requires_tools]

    assert requiring
    assert {s.name: unknown for s in requiring if (unknown := _unknown(s.requires_tools))} == {}
    # And by its name now: a required old name is the first test's to catch, by its frontmatter.
    assert {s.name: [n for n in s.requires_tools if n in OLD_TOOL_NAMES] for s in requiring} == {
        s.name: [] for s in requiring
    }


def test_the_check_catches_a_tool_atlas_lacks_and_one_named_the_old_way() -> None:
    assert _unknown(("WebSearch", "web_search", "TeleportUser")) == ["TeleportUser"]
    assert old_names_in("---\nrequires_tools: [web_search]\n---\nUse web_search.\n", "x.md") == [
        "web_search",
        "web_search",
    ]


def test_the_rewrite_names_each_tool_as_it_is_now_and_says_what_its_old_name_implied() -> None:
    old = (
        "---\nname: x\nrequires_tools: [email_send, slack_send, skill_view]\n---\n"
        "Save it with skill_reset. Send it with `email_send` or `slack_send`. With send_now,"
        " email_send sends at once. Look it up with tool_search and tool_describe, then"
        " mac_file_read it. Propose `routine` with action create; a routine runs daily."
        " Day.ai lists `read_file`.\n"
    )

    assert rewritten(old, "using-dayai/references/workflows.md") == (
        "---\nname: x\nrequires_tools: [DraftExternalMessage, Skill]\n---\n"
        "Save it with UpdateSkill (action delete). Send it with `DraftExternalMessage`. With"
        " send_now, SendEmail sends at once. Look it up with GetDynamicTools, then"
        " Read (with the Mac's machineId) it. Propose `UpdateRoutine` with action create; a"
        " routine runs daily. Day.ai lists `read_file`.\n"
    )
    assert rewritten(rewritten(old, "x.md"), "x.md") == rewritten(old, "x.md")
