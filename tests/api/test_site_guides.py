"""Grok Bot's site playbooks come in as site guides (`site-<site>`): a real run loads one by name,
with steps for the browser subagent, and finds it by what the user asks about."""

from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool, skill_names
from tests.fakes.fake_openai import FakeOpenAI


def test_site_bestbuy_loads_with_steps_for_the_browser_subagent(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    loaded = run_tool(fake_openai, rpc, "Skill", {"name": "site-bestbuy"}).result

    told = loaded["content"]
    assert "# Site guide: Best Buy" in told
    assert "Read this before you dispatch a computerUse subagent to this site." in told
    assert "paste the Dispatch snippet into the Task text as written" in told
    assert "Run the page script with RunBrowserCode: async (page) =>" in told
    assert "Without it, read rendered text from ReadPageElements or FindPageElements" in told


def test_a_query_about_best_buy_stock_finds_site_bestbuy(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    text = run_tool(fake_openai, rpc, "Skill", {"query": "best buy stock"}).result["matches"]

    assert "site-bestbuy" in skill_names(text)
    assert (
        "- site-bestbuy: Best Buy site guide: search by name, or price, stock or pickup for a SKU."
        in text.splitlines()
    )
