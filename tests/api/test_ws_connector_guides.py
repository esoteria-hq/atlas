"""Connected app instructions load through the same public tools on every general surface."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from atlas.api.connectors import connectors
from atlas.harness.chat_sections import CONNECTOR_GUIDE_FIRST
from atlas.tools.registry import namespace_of
from tests.api.app_sign_ins import connect_app
from tests.api.finance_chat import connect_brex, switch_finance
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, tool_output
from tests.fakes.fake_brex import BrexUser, FakeBrex
from tests.fakes.fake_mcp_vendor import FakeMcpVendor, VendorUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.mcp_vendors import serve_hunter_tools


def test_model_receives_guidance_for_complex_work_without_full_guide_injection(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply("Ready.")
    rpc.submit(rpc.call("session.create")["session_id"], "Ready?")
    instructions = prompt_sent(fake_openai.requests[-1])

    # The chat's Skills section says it in one sentence with the same triggers.
    assert CONNECTOR_GUIDE_FIRST in instructions
    assert "# Hunter task procedures" not in instructions


def test_every_builtin_connector_has_a_loadable_usage_guide(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    guides = ["using-" + c.id.replace("_", "-") for c in connectors()]
    # A few loads a turn, so no turn's results pass what one turn shows the model.
    for turn in range(0, len(guides), 10):
        fake_openai.reply(
            *(ToolCall("Skill", {"name": g}, call_id=g) for g in guides[turn : turn + 10])
        )
    fake_openai.reply("Loaded.")
    rpc.submit(rpc.call("session.create")["session_id"], "Load every connector's guide")
    missing = [g for g in guides if "content" not in tool_output(fake_openai, g)]
    assert missing == []
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "using-notion"}).result
    assert loaded["content"]
    assert "references/workflows.md" in loaded["files"]


def test_disabled_guide_is_not_suggested_for_a_connected_app(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, VendorUser("user@acme.com", name="User", team="1001"))
    rpc.call("skill.enable", {"id": "bundled:using-hunter", "enabled": False})
    found = run_tool(
        fake_openai, rpc, "SearchAppActions", {"app": "hunter", "query": "email finder"}
    ).result
    assert found["actions"]
    assert "hunter" not in found["usage_guides"]


REMIND_HUNTER = (
    'Before your next Hunter tool call, load the Hunter guide with Skill (name "using-hunter") '
    "and follow it."
)


def test_an_apps_action_reminds_of_that_apps_guide_and_a_search_over_every_app_does_not(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_hunter: FakeMcpVendor
) -> None:
    serve_hunter_tools(fake_hunter)
    connect_app(rpc, browser, fake_hunter, VendorUser("user@acme.com", name="User", team="1001"))

    run_tool(fake_openai, rpc, "RunAppAction", {"app": "hunter", "action": "List-Leads-Lists"})
    assert tool_output(fake_openai, "call-1").get("atlas_news") == [REMIND_HUNTER]

    run_tool(fake_openai, rpc, "SearchAppActions", {"query": "my leads lists"})
    assert REMIND_HUNTER not in tool_output(fake_openai, "call-1").get("atlas_news", [])
    run_tool(fake_openai, rpc, "SearchAppActions", {"query": "leads lists", "app": "hunter"})
    assert tool_output(fake_openai, "call-1").get("atlas_news") == [REMIND_HUNTER]


@pytest.mark.parametrize(
    ("tool", "guide"),
    [
        ("SearchSlack", "using-slack"),
        ("FindNotionRows", "using-notion"),
        ("SearchLinear", "using-linear"),
        ("ReadFigmaFile", "using-figma"),
        ("ListGitHubRepositories", "using-github"),
        ("SearchGoogleMethods", "using-google"),
        ("SearchMicrosoftMethods", "using-microsoft"),
        ("SearchX", "using-x-official"),
    ],
)
def test_native_discovery_links_its_loadable_guide(
    rpc: Rpc, fake_openai: FakeOpenAI, tool: str, guide: str
) -> None:
    described = run_tool(
        fake_openai, rpc, "GetDynamicTools", {"namespace": namespace_of(tool), "toolName": tool}
    ).result
    assert described["usage_guide"] == guide
    assert run_tool(fake_openai, rpc, "Skill", {"name": guide}).result["content"]


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_method_search_links_provider_guidance(
    rpc: Rpc, fake_openai: FakeOpenAI, provider: str
) -> None:
    found = run_tool(fake_openai, rpc, provider + "_api_search", {"query": "files"}).result
    assert found["methods"]
    assert found["usage_guides"] == {provider: "using-" + provider}


def test_finance_discovery_links_only_the_selected_provider(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, BrexUser("user-1", "user@acme.com", "User", "One"))
    found = run_tool(fake_openai, rpc, "ListFinanceActions", {"app": "brex"}).result
    assert found["actions"]
    assert found["usage_guides"] == {"brex": "using-brex"}


def test_switched_off_finance_is_not_suggested_by_native_discovery(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, BrexUser("user-1", "user@acme.com", "User", "One"))
    switch_finance(brex=False)
    described = run_tool(
        fake_openai,
        rpc,
        "GetDynamicTools",
        {"namespace": "finance", "toolName": "ListFinanceActions"},
    ).result
    assert "brex" not in described.get("usage_guides", {})
    assert described["availability"]["category"] == "not_connected"


@pytest.mark.parametrize(
    "content",
    [
        "Invalid personal instructions without frontmatter.",
        "---\nname: using-notion\ndescription: Custom method\n"
        "requires_tools: [missing-notion-tool]\n---\nUse the unavailable tool.",
    ],
)
def test_unusable_personal_override_is_not_replaced_by_a_bundled_guide_link(
    rpc: Rpc, fake_openai: FakeOpenAI, isolated_home: Path, content: str
) -> None:
    folder = isolated_home / "skills/using-notion"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(content)
    described = run_tool(
        fake_openai, rpc, "GetDynamicTools", {"namespace": "notion", "toolName": "SearchNotion"}
    ).result
    assert "usage_guide" not in described
    assert "notion" not in described.get("usage_guides", {})
