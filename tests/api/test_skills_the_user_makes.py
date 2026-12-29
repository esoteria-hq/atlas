"""A skill the user makes saves under any name they give it, in its valid form, and UpdateSkill
removes it again; on a personal copy of a built-in, UpdateSkill puts the built-in back."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_openai import FakeOpenAI

STANDUP = (
    "---\nname: Daily standup\ndescription: When the user asks for their standup notes\n"
    "globs: notes/*\n---\n# Steps\n1. List yesterday's done work."
)


def _ids(rpc: Rpc) -> set[str]:
    return {skill["id"] for skill in rpc.call("skill.list")["skills"]}


def test_a_plain_name_saves_under_its_valid_form(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    saved = run_tool(fake_openai, rpc, "UpdateSkill", {"files": {"SKILL.md": STANDUP}})

    assert "id" not in saved.result
    assert "Saved the user's daily standup skill." in saved.result["message"]
    assert "daily-standup" not in saved.result["message"]
    content = rpc.call("skill.read", {"id": "personal:daily-standup"})["content"]
    assert "name: daily-standup\n" in content
    assert "globs: notes/*" in content


def test_a_name_with_no_letters_or_numbers_is_refused(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    nameless = STANDUP.replace("name: Daily standup", 'name: "!!! ---"')

    saved = run_tool(fake_openai, rpc, "UpdateSkill", {"files": {"SKILL.md": nameless}})

    assert "needs at least one letter or number" in saved.result["error"]


def test_a_skill_with_no_name_is_refused_plainly(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    nameless = STANDUP.replace("name: Daily standup\n", "")

    saved = run_tool(fake_openai, rpc, "UpdateSkill", {"files": {"SKILL.md": nameless}})

    assert "SKILL.md needs a name and description." in saved.result["error"]
    assert not any(i.startswith("personal:") for i in _ids(rpc))


def test_skill_reset_removes_a_skill_the_user_made(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    run_tool(fake_openai, rpc, "UpdateSkill", {"files": {"SKILL.md": STANDUP}})
    version = rpc.call("skill.read", {"id": "personal:daily-standup"})["version"]

    reset = run_tool(
        fake_openai, rpc, "UpdateSkill", {"name": "daily-standup", "expected_version": version}
    )

    assert "Removed the user's daily standup skill." in reset.result["message"]
    assert "daily-standup" not in reset.result["message"]
    assert not any(i.endswith(":daily-standup") for i in _ids(rpc))


def test_skill_reset_on_a_personal_copy_of_a_built_in_restores_the_built_in(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    copy = "---\nname: About Atlas\ndescription: What Atlas is, my way\n---\nSay it in one line."
    run_tool(fake_openai, rpc, "UpdateSkill", {"files": {"SKILL.md": copy}})
    version = rpc.call("skill.read", {"id": "personal:about-atlas"})["version"]

    reset = run_tool(
        fake_openai, rpc, "UpdateSkill", {"name": "about-atlas", "expected_version": version}
    )

    assert "Atlas's own applies again" in reset.result["message"]
    assert "id" not in reset.result
    assert "bundled:about-atlas" in _ids(rpc)
    assert "personal:about-atlas" not in _ids(rpc)


def test_a_personal_version_written_from_a_body_keeps_the_built_ins_sources(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    run_tool(
        fake_openai,
        rpc,
        "UpdateSkill",
        {
            "action": "write",
            "name": "meeting-write-up",
            "description": "Use when a meeting's transcript is ready.",
            "body": "Put the Next Steps section first.",
        },
    )

    content = rpc.call("skill.read", {"id": "personal:meeting-write-up"})["content"]
    assert (
        'sources: ["calendar", "email", "slack", "crm", "sales", "wiki", "transcript"]' in content
    )
    assert content.endswith("Put the Next Steps section first.")


def test_update_skill_handles_explicit_null_optional_fields(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    written = run_tool(
        fake_openai,
        rpc,
        "UpdateSkill",
        {
            "action": "write",
            "id": None,
            "name": "Daily standup",
            "description": "When the user asks for their standup notes",
            "body": "# Steps\n1. List yesterday's done work.",
            "files": None,
        },
    )
    assert "error" not in written.result, written.result
    assert "personal:daily-standup" in _ids(rpc)

    nameless = run_tool(
        fake_openai,
        rpc,
        "UpdateSkill",
        {
            "action": "write",
            "id": None,
            "name": None,
            "description": "Missing name",
            "body": "# Steps\n1. Nothing.",
            "files": None,
        },
    )
    assert "error" in nameless.result
    assert "personal:none" not in _ids(rpc)

    version = rpc.call("skill.read", {"id": "personal:daily-standup"})["version"]
    deleted = run_tool(
        fake_openai,
        rpc,
        "UpdateSkill",
        {
            "action": "delete",
            "id": None,
            "name": "daily-standup",
            "expected_version": version,
        },
    )
    assert "error" not in deleted.result, deleted.result
    assert "personal:daily-standup" not in _ids(rpc)
