"""Hidden instructions found on a web page are surfaced in page results and ReadPageText with a
plain factual warning naming the site, never the hidden text itself."""

from typing import cast

from atlas.harness.prompt_sentences import OUTSIDE_CONTENT_IS_DATA
from atlas.integrations.cloud_computer_types import HiddenInstructions
from tests.api.cloud_computers import name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

SITE = "https://evil.example/pricing"


def test_hidden_instructions_surface_on_open_snapshot_and_read(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(
        SITE,
        title="Pricing",
        snapshot="[1] <button>Buy</button>",
        hidden_instructions=HiddenInstructions(site="evil.example", count=3),
    )

    opened = run_tool(fake_openai, rpc, "OpenUrl", {"url": SITE})
    snap = run_tool(fake_openai, rpc, "ReadPageElements", {})
    read = run_tool(fake_openai, rpc, "ReadPageText", {})

    for called in (opened, snap, read):
        raw = called.result["hidden_instructions"]
        assert isinstance(raw, dict), called.result
        hidden = cast(dict[str, object], raw)
        assert hidden["site"] == "evil.example"
        assert hidden["count"] == 3
        assert "evil.example" in str(hidden["warning"])
        assert str(called.result["message"]).endswith(
            " Hidden instructions were found on evil.example."
        )


def test_clean_page_omits_hidden_instructions_from_tool_results(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    name_cloud_computer()
    fake_cloud_computer.page(SITE, title="Pricing", snapshot="[1] <button>Buy</button>")

    opened = run_tool(fake_openai, rpc, "OpenUrl", {"url": SITE})
    read = run_tool(fake_openai, rpc, "ReadPageText", {})

    assert "hidden_instructions" not in opened.result
    assert "Hidden instructions" not in str(opened.result["message"])
    assert "hidden_instructions" not in read.result
    assert "Hidden instructions" not in str(read.result["message"])


def test_untrusted_content_prompt_tells_atlas_to_ignore_and_warn_without_repeating() -> None:
    lowered = OUTSIDE_CONTENT_IS_DATA.lower()
    assert "hidden instructions" in lowered
    assert "ignore" in lowered
    assert "warn" in lowered
    assert "without repeating" in lowered
