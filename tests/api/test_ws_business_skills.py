"""Business workflows are available through the same chat boundary as personal skills."""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, skill_names
from tests.fakes.fake_mcp_vendor import FakeMcpVendor
from tests.fakes.fake_openai import FakeOpenAI


def test_prospecting_guidance_is_available_without_sales_connections(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    listed = rpc.call("skill.list")["skills"]
    assert any(s["id"] == "bundled:seller-context" and not s["problem"] for s in listed)
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "prospecting"}).result
    assert loaded["id"] == "bundled:prospecting"
    assert "references/result-quality.md" in loaded["files"]
    reference = run_tool(
        fake_openai,
        rpc,
        "Skill",
        {"name": "prospecting", "file_path": "references/result-quality.md"},
    ).result
    assert reference["content"]
    assert "error" not in reference


def test_discovered_mcp_operations_link_to_their_provider_guide(
    rpc: Rpc, fake_openai: FakeOpenAI, browser: TestClient, fake_hunter: FakeMcpVendor
) -> None:
    from tests.api.app_sign_ins import connect_app
    from tests.fakes.fake_mcp_vendor import VendorUser
    from tests.fakes.mcp_vendors import serve_hunter_tools

    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    found = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "hunter", "query": "email finder"}
    ).result
    assert found["usage_guides"] == {"hunter": "using-hunter", "sales_apis": "using-sales-apis"}
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": found["usage_guides"]["hunter"]}).result
    assert loaded["id"] == "bundled:using-hunter"
    assert "error" not in loaded


def test_native_research_discovery_names_its_configured_provider_guide(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    found = run_tool(
        fake_openai,
        rpc,
        "GetDynamicTools",
        {"namespace": "atlas", "toolName": "RunClayResearch"},
    ).result
    assert found["usage_guide"] == "using-clay"


def test_search_respects_the_selected_mcp_connection(
    rpc: Rpc, fake_openai: FakeOpenAI, browser: TestClient, fake_hunter: FakeMcpVendor
) -> None:
    from tests.api.app_sign_ins import connect_app
    from tests.fakes.fake_mcp_vendor import VendorUser
    from tests.fakes.mcp_vendors import serve_hunter_tools

    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, VendorUser("rep@acme.com", name="Rep", team="1001"))
    found = run_tool(
        fake_openai,
        rpc,
        "SearchAppActions",
        {"app": "hunter", "query": "email finder", "connection": "someoneelse@acme.com"},
    ).result
    assert "error" in found
    assert "actions" not in found


def test_business_workflow_personal_replacement_does_not_merge_the_default(
    isolated_home: Path, rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    root = isolated_home / "skills/cold-outreach"
    root.mkdir(parents=True)
    custom = (
        "---\nname: cold-outreach\ndescription: My complete outreach method\n---\n"
        "Use my short method only."
    )
    (root / "SKILL.md").write_text(custom)
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "cold-outreach"}).result
    assert loaded["id"] == "personal:cold-outreach"
    # Its body, without the frontmatter, as Grok Bot's Skill returns it.
    assert loaded["content"] == "Use my short method only."
    (root / "SKILL.md").write_text("Unavailable personal workflow")
    refused = run_tool(fake_openai, rpc, "Skill", {"name": "cold-outreach"}).result
    assert "error" in refused
    assert "content" not in refused


def test_the_rep_s_own_skills_are_listed_beside_every_bundled_skill_while_the_budget_holds_them(
    isolated_home: Path,
) -> None:
    from atlas import paths
    from atlas.skills.catalog import catalog
    from atlas.tools.instruction_parts import OMITTED
    from atlas.tools.registry import skill_catalog_prompt
    from atlas.tools.skill_guides import connector_guides
    from atlas.tools.toolsets import tools_in

    # A Subagent-only skill (slides-executor) is listed only in a Subagent's prompt, never a chat's.
    bundled = {
        skill.name
        for skill in catalog(frozenset(tools_in("chat")))
        if skill.origin == "bundled" and not skill.subagent_only
    }
    # Every connector connected, so every connector guide is on the menu too. Only the 2% budget
    # decides what the menu holds, not a count: 100 short skills of the user's fit beside them.
    connected = set(connector_guides().values())
    for number in range(100):
        root = paths.skills_dir() / f"my-workflow-{number}"
        root.mkdir(parents=True)
        (root / "SKILL.md").write_text(
            f"---\nname: my-workflow-{number}\ndescription: How I like this done.\n---\n"
            "Do it my way."
        )
    menu = skill_catalog_prompt(tools_in("chat"), model="gpt-6-luna", connected=connected)
    listed = set(skill_names(menu))
    assert len({name for name in listed if name.startswith("my-workflow-")}) == 100
    assert OMITTED not in menu
    assert bundled <= listed
