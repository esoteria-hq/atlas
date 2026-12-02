"""Skill as Grok Bot's Skill tool: a query finds skills listed in the prompt or not, a name
loads one (its SKILL.md body without the frontmatter, and its own files, never the import records
kept for the developer), and a name that isn't a skill's gets the closest ones."""

from pathlib import Path

import pytest

from tests.api.rpc import Rpc
from tests.api.tool_runs import permitted_capabilities, run_tool, skill_names
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent

CLOSING = "Call Skill with one of these names to load it."


def _listed(rpc: Rpc, fake_openai: FakeOpenAI) -> str:
    """The prompt's Skills section, as a new chat's first request carried it."""
    fake_openai.reply("Ready.")
    asked = len(fake_openai.requests)
    rpc.submit(rpc.call("session.create")["session_id"], "Ready?")
    instructions = prompt_sent(fake_openai.requests[asked])
    start = instructions.index("# Skills\n")
    return instructions[start:].partition("\n\n")[0]


def test_a_query_returns_at_most_ten_lines_and_loads_nothing(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    result = run_tool(fake_openai, rpc, "Skill", {"query": "Notion"}).result

    text = result["matches"]
    assert text.endswith(CLOSING)
    # Notion's guide and its fourteen connector skills all name it: ten of them come back, the
    # guide for the app the words name first.
    assert all("notion" in name for name in skill_names(text))
    assert len(skill_names(text)) == 10
    assert skill_names(text)[0] == "using-notion"
    assert "content" not in result


def test_a_query_puts_the_skill_named_by_its_words_first(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    root = isolated_home / "skills" / "renewal-pack"
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: renewal-pack\ndescription: Prepare a customer's pricing pack\n---\nSteps."
    )

    text = run_tool(fake_openai, rpc, "Skill", {"query": "renewal pack"}).result["matches"]

    assert skill_names(text)[0] == "renewal-pack"
    assert "- renewal-pack: Prepare a customer's pricing pack" in text.splitlines()


def test_a_near_miss_name_gets_the_closest_skills_instead_of_an_error(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    result = run_tool(fake_openai, rpc, "Skill", {"name": "using-notion-guide"}).result

    assert "error" not in result
    assert skill_names(result["matches"])[0] == "using-notion"
    assert result["matches"].endswith(CLOSING)


def test_a_subagent_only_skill_is_never_offered_to_the_chat_but_loads_by_name(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # A chat that searched "make a slide deck" got slides-executor, the builder's procedure,
    # beside slides, its own (PR #262's review).
    root = isolated_home / "skills" / "diligence-checklist"
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text(
        "---\nname: diligence-checklist\ndescription: Checklist for supplier due diligence\n"
        "subagent_only: true\n---\nCheck each vendor."
    )
    assert "diligence-checklist" not in _listed(rpc, fake_openai)

    found = run_tool(fake_openai, rpc, "Skill", {"query": "diligence checklist"}).result
    decks = run_tool(fake_openai, rpc, "Skill", {"query": "make a slide deck"}).result
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "diligence-checklist"}).result

    assert "diligence-checklist" not in skill_names(found["matches"])
    assert "slides" in skill_names(decks["matches"])
    assert "slides-executor" not in skill_names(decks["matches"])
    assert loaded["content"].endswith("Check each vendor.")


def test_name_and_query_together_are_refused(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    result = run_tool(fake_openai, rpc, "Skill", {"name": "using-notion", "query": "notion"}).result

    assert "error" in result


def test_skills_list_is_no_longer_offered(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    offered = permitted_capabilities(fake_openai, rpc)

    assert "Skill" in offered
    assert "skills_list" not in offered


@pytest.mark.parametrize(
    ("misspelled", "expected"), [("purchses", "purchases"), ("scheduing", "scheduling")]
)
def test_a_misspelled_name_suggests_the_closest_skill(
    misspelled: str, expected: str, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    result = run_tool(fake_openai, rpc, "Skill", {"name": misspelled}).result

    assert skill_names(result["matches"])[0] == expected
    assert "content" not in result


def test_a_typo_keeps_each_source_qualified_match(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for folder in ("one", "two"):
        root = isolated_home / "skills" / folder
        root.mkdir(parents=True)
        (root / "SKILL.md").write_text(
            "---\nname: duplicate\ndescription: Shared workflow name\n---\nSteps."
        )
    result = run_tool(fake_openai, rpc, "Skill", {"name": "duplcate"}).result

    lines = result["matches"].splitlines()
    assert lines[:2] == [
        "- personal:one: Shared workflow name",
        "- personal:two: Shared workflow name",
    ]


def test_a_loaded_skill_is_its_body_and_its_own_files_never_the_import_records(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "cold-outreach"}).result
    record = run_tool(
        fake_openai, rpc, "Skill", {"name": "cold-outreach", "file_path": "CHANGES.md"}
    ).result

    assert loaded["content"].startswith("# Cold outreach")
    assert "name: cold-outreach" not in loaded["content"]
    assert loaded["name"] == "cold-outreach" and loaded["description"]
    assert "references/first-touch.md" in loaded["files"]
    assert [
        f for f in loaded["files"] if f in ("CHANGES.md", "SOURCE.json") or "licenses/" in f
    ] == []
    assert "error" in record
