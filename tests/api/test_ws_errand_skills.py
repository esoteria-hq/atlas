"""Errands, scheduling and send-on-behalf, as skills
(docs/specs/2026-10-29-errand-skills.md): in a real run
they load by name with their can't-do lines, and a query in the user's words finds them."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, skill_names
from tests.fakes.fake_openai import FakeOpenAI


def test_a_query_to_cancel_a_subscription_finds_subscription_management(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    result = run_tool(fake_openai, rpc, "Skill", {"query": "cancel subscription"}).result

    assert "subscription-management" in skill_names(result["matches"])
    assert "content" not in result
