"""A connector skill, a plugin skill for a connector Atlas has, is listed only while that
connector is connected, as its connector guide is."""

from contextlib import closing

from atlas.hosted_mcp_catalog import presets
from atlas.store import custom_mcp
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.api.prompt_lists import skill_list
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, skill_names
from tests.fakes.fake_openai import FakeOpenAI, prompt_sent, task_note

SKILLS_CHANGED = "Skills changed since this chat began"


def _listed(instructions: str) -> set[str]:
    return set(skill_names(skill_list(instructions)))


def _connect(provider: str) -> None:
    with closing(connect()) as database:
        save_connection(
            database, provider=provider, address="maya@acme.com", name="", scopes=(), now=1.0
        )
        database.commit()


def test_with_nothing_connected_no_notion_skill_is_listed(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Ready.")
    rpc.submit(rpc.call("session.create")["session_id"], "Write up the launch plan")

    listed = _listed(prompt_sent(fake_openai.requests[-1]))
    assert {name for name in listed if name.startswith(("notion-", "slack-"))} == set()


def test_an_unlisted_notion_skill_loads_by_name_and_is_found_by_a_query(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "notion-tasks-build"}).result
    found = run_tool(fake_openai, rpc, "Skill", {"query": "notion task board setup"}).result

    assert loaded["name"] == "notion-tasks-build"
    assert "# Build Task from Notion" in loaded["content"]
    assert "notion-tasks-setup" in skill_names(found["matches"])


def test_connecting_notion_mid_chat_names_its_skills_in_the_note_and_leaves_the_prompt(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Ready.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Write up the launch plan")
    frozen = prompt_sent(fake_openai.requests[-1])

    _connect("notion")
    fake_openai.reply("Updated.")
    rpc.submit(session, "Now put it in Notion")

    note = task_note(fake_openai.requests[-1]).split(SKILLS_CHANGED, 1)[1]
    added = set(skill_names(note))
    assert {"using-notion", "notion-create-page", "notion-search", "notion-tasks-build"} <= added
    assert len({name for name in added if name.startswith("notion-")}) == 14
    assert {name for name in added if name.startswith("slack-")} == set()
    assert prompt_sent(fake_openai.requests[-1]) == frozen


def _connect_hosted(preset_id: str) -> None:
    preset = next(p for p in presets() if p.id == preset_id)
    with closing(connect()) as database:
        custom_mcp.save(
            database,
            name=preset.name,
            url=preset.url,
            auth=preset.auth,
            tools=[],
            now=1.0,
            preset_id=preset.id,
        )


def test_a_chat_begun_with_slack_connected_lists_its_skills(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _connect("slack")
    fake_openai.reply("Ready.")
    rpc.submit(rpc.call("session.create")["session_id"], "Summarise #acme-deal")

    listed = _listed(prompt_sent(fake_openai.requests[-1]))
    assert {"slack-messaging", "slack-search", "slack-block-kit"} <= listed
    assert {name for name in listed if name.startswith("notion-")} == set()


def test_connecting_a_hosted_mcp_preset_lists_its_guide_and_only_its_skills(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _connect_hosted("granola")
    fake_openai.reply("Ready.")
    rpc.submit(rpc.call("session.create")["session_id"], "Prep for my customer call")

    listed = _listed(prompt_sent(fake_openai.requests[-1]))
    assert {
        "using-hosted-mcp-productivity",
        "granola-context",
        "granola-prep",
        "granola-review",
    } <= listed
    assert {name for name in listed if name.startswith(("webflow-", "revenuecat-"))} == set()
