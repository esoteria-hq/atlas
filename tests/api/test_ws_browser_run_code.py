"""browser_run_code, the computerUse tool
(docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md)."""

from atlas.tools.registry import AsItRuns, effects
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.api.rpc import Rpc
from tests.api.tool_runs import permitted_capabilities, run_tool
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_openai import FakeOpenAI

CODE = "async (page) => (await page.getByRole('row').allInnerTexts())"


def test_a_script_returns_what_it_found_with_the_page(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/run-code"] = {
        "result": ["Priya Shah 555-0101", "Dana Lee 555-0102"],
        "stdio": [{"stream": "stdout", "text": "2 rows"}],
    }

    called = run_tool(fake_openai, rpc, "RunBrowserCode", {"code": CODE})

    [ran] = [r.body for r in fake_cloud_computer.requests if r.path == "/browser/run-code"]
    assert ran["code"] == CODE
    assert called.result["result"] == ["Priya Shah 555-0101", "Dana Lee 555-0102"]
    assert called.result["stdio"] == [{"stream": "stdout", "text": "2 rows"}]
    assert "url" in called.result and "snapshot" in called.result


def test_a_refused_send_comes_back_as_an_error_naming_click_element(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    said = (
        'Clicking that would press "Send now", which sends or changes something for someone '
        "else: stop the script before it and press that one with ClickElement, so it goes "
        "through its card."
    )
    fake_cloud_computer.action_results["/browser/run-code"] = {
        "error": {"code": "policy_denied", "message": said}
    }

    called = run_tool(fake_openai, rpc, "RunBrowserCode", {"code": CODE})

    assert called.result["code"] == "policy_denied"
    assert "ClickElement" in called.result["error"]


def test_auto_review_checks_the_script_as_it_runs() -> None:
    assert isinstance(effects("RunBrowserCode").auto_review, AsItRuns)


def test_only_the_computer_use_subagent_runs_scripts(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    name_cloud_computer()

    assert "RunBrowserCode" not in permitted_capabilities(fake_openai, rpc)


NO_RUNTIME = {
    "error": {
        "code": "runtime_unavailable",
        "message": "browser_run_code isn't installed on this cloud computer: do each step with "
        "the other browser tools.",
    }
}


def test_a_script_on_an_atlas_whose_chrome_has_no_playwright_says_the_installer_adds_it(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_atlas_chrome()
    fake_cloud_computer.action_results["/browser/run-code"] = NO_RUNTIME

    called = run_tool(fake_openai, rpc, "RunBrowserCode", {"code": CODE})

    assert called.step["summary"] == (
        "Scripts can't run in Atlas's browser here: they need Node.js and Playwright. Install"
        " Node.js 24 if this computer has none; running Atlas's installer again adds Playwright."
    )
    assert called.result["code"] == "runtime_unavailable"
    assert "ClickElement" in called.result["error"]


def test_a_script_on_a_cloud_computer_with_no_playwright_says_it_didn_t_run(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    name_cloud_computer()
    fake_cloud_computer.action_results["/browser/run-code"] = NO_RUNTIME

    called = run_tool(fake_openai, rpc, "RunBrowserCode", {"code": CODE})

    assert called.step["summary"] == (
        "Scripts can't run in Atlas's browser here: they need Node.js and Playwright."
    )
