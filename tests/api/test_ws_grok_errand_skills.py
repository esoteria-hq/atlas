"""Grok Bot's errands, scheduling and send-on-behalf, imported as skills
(.scratch/skills-upgrade/issues/10-grok-errands-scheduling-and-send-on-behalf.md): in a real run
they load by name with their can't-do lines, and a query in the user's words finds them."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, skill_names
from tests.fakes.fake_openai import FakeOpenAI


def test_purchases_loads_by_name_with_the_vault_and_no_wallet_atlas_lacks(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "purchases"}).result

    told = loaded["content"]
    assert loaded["id"] == "bundled:purchases"
    assert "# Purchases" in told
    assert "A Link purchase goes through `RequestCardPurchase`" in told
    for capability in ("saved cards", "a spend log"):
        assert f"Atlas can't do this step yet: {capability}" in told, capability
    # Atlas has no X Money or Shop Pay, so nothing of them is left to read as live (2026-11-04).
    assert "X Money" not in loaded["description"] + told
    assert "Shop Pay" not in told
    # The Vault shipped: checkout contact details come from it and the user's own card goes in
    # through the Secure Form, while a card kept in the Vault stays a gap (it holds none).
    assert "Atlas can't do this step yet: the password vault" not in told
    assert "call ListVaultEntries before you ask the user for one" in told
    assert "in the Vault (EditVaultEntry or SaveVaultEntry) without asking first" in told
    assert 'send the Secure Form (RequestUserForm, reason "checkout"' in told
    assert {"SOURCE.json", "CHANGES.md"}.isdisjoint(loaded["files"])


def test_scheduling_loads_by_name_with_atlas_calendar_tools(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "scheduling"}).result

    told = loaded["content"]
    assert loaded["id"] == "bundled:scheduling"
    assert "History is a lead, not consent." in told
    for tool in ("ListCalendarEvents", "FindFreeTime", "EditCalendarEvent"):
        assert tool in told, tool
    assert {"SOURCE.json", "CHANGES.md"}.isdisjoint(loaded["files"])


def test_a_query_to_cancel_a_subscription_finds_subscription_management(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    result = run_tool(fake_openai, rpc, "Skill", {"query": "cancel subscription"}).result

    assert "subscription-management" in skill_names(result["matches"])
    assert "content" not in result
