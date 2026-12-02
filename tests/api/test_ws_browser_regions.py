"""Scoped browser observations preserve typed identity, limits and normal saved originals."""

import pytest

from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.test_ws_browser_actions import described
from tests.api.tool_runs import browse, tool_output
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.fixture(autouse=True)
def regions(fake_cloud_computer: FakeCloudComputer) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/regions"] = {
        "url": "https://crm.test/leads",
        "title": "Lead review",
        "regions": [{"scope_id": "leads", "role": "table", "label": "Priority leads"}],
        "omitted": 0,
        "truncated": False,
        "source_snapshot_chars": 14000,
        "limitation": "SDK visibility filters apply.",
    }
    fake_cloud_computer.action_results["/browser/read-region"] = {
        "url": "https://crm.test/leads",
        "title": "Lead review",
        "scope_id": "leads",
        "snapshot": "Priya Nair:91\n[7]<button />Mark reviewed",
        "revision": "a" * 64,
        "start": 0,
        "next_start": None,
        "characters": 42,
        "truncated": False,
        "nodes_limited": False,
        "depth_limited": False,
        "source_snapshot_chars": 14000,
        "limitation": "SDK visibility filters apply.",
    }


def test_region_discovery_and_read_preserve_facts_identity_and_requested_limits(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    limits = {
        "scope_id": "leads",
        "interactive_only": True,
        "depth": 6,
        "max_nodes": 100,
        "max_chars": 6000,
    }
    browse(
        fake_openai,
        rpc,
        "Read the priority leads table",
        ToolCall("ListPageRegions", {"max_regions": 10}, call_id="found"),
        ToolCall("ReadPageRegion", limits, call_id="read"),
    )
    found, read = tool_output(fake_openai, "found"), tool_output(fake_openai, "read")
    assert found["regions"][0]["scope_id"] == "leads"
    assert "Priya Nair:91" in read["snapshot"] and "[7]" in read["snapshot"]
    assert read["revision"] == "a" * 64 and "untrusted" in read
    [sent] = [row for row in fake_cloud_computer.requests if row.path == "/browser/read-region"]
    assert sent.body["scope_id"] == "leads" and sent.body["depth"] == 6
    assert sent.body["max_nodes"] == 100 and sent.body["interactive_only"] is True
    assert sent.body["task_id"] and sent.body["epoch"] is not None


def test_a_long_regional_chunk_uses_existing_saved_originals(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    text = "\n".join(f"Account {i}: verified lead {i}" for i in range(600))
    fake_cloud_computer.action_results["/browser/read-region"].update(
        {"snapshot": text, "characters": len(text)}
    )
    session = browse(
        fake_openai,
        rpc,
        "Read the leads region",
        ToolCall("ReadPageRegion", {"scope_id": "leads", "max_chars": 30000}, call_id="read"),
    )
    read = tool_output(fake_openai, "read")
    assert read["saved_as"].startswith("saved/")
    assert "verified lead 0" in read["snapshot"] and "verified lead 599" in read["snapshot"]
    assert len(read["snapshot"]) < len(text)
    # The chat reads the original its computerUse Subagent's read saved.
    fake_openai.reply(
        ToolCall("Read", {"path": read["saved_as"], "offset": 320, "limit": 3}, call_id="original")
    )
    fake_openai.reply("Read the original regional facts.")
    rpc.submit(session, "Read lines320 to322 of the saved regional result")
    original = tool_output(fake_openai, "original")
    assert "Account 319: verified lead 319" in original["content"]
    assert "Account 321: verified lead 321" in original["content"]


def test_scoped_read_discovery_has_bounded_revision_checked_continuations(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    tools = described(fake_openai, rpc, "ListPageRegions", "ReadPageRegion")
    props = tools["ReadPageRegion"]["parameters"]["properties"]
    assert props["max_chars"]["maximum"] == 30000
    assert props["max_nodes"]["maximum"] == 5000
    assert "revision" in props and "scope_id" in props and "selector" not in props
