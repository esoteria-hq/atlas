"""A helper's prompt describes only what that helper has: no cloud computer, browser, curl, route
order or mail app it lacks."""

from collections.abc import Collection
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas.harness.prompt import build_system_prompt
from atlas.tools.registry import subagent_manifest
from atlas.tools.toolsets import tools_in
from tests.api.cloud_computers import name_atlas_chrome, name_cloud_computer
from tests.harness.run_kinds import kind

STARTED = datetime(2026, 11, 4, 9, 30, tzinfo=UTC)


def helper(
    subagent_type: str = "executor",
    *,
    cloud_computer: bool,
    tools: Collection[str] | None = None,
    readonly: bool = False,
) -> str:
    names = subagent_manifest(subagent_type, readonly=readonly).gives if tools is None else tools  # pyright: ignore[reportArgumentType] - the tests pass the Literal's values as plain strings
    return build_system_prompt(
        kind=kind("child", subagent_type, subagent=True),
        trigger="job",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/Berlin"),
        tool_names={*names, "GetDynamicTools", "CallDynamicTool"},
        instructions="Your assignment: research Acme's pricing.",
        readonly=readonly,
        cloud_computer=cloud_computer,
    )


def test_a_helper_without_a_cloud_computer_is_told_it_has_none() -> None:
    text = helper(cloud_computer=False)

    assert "This Atlas has no cloud computer yet" in text
    assert "/data/home" not in text and "a desktop with a browser" not in text
    assert "cloud computer's clock" not in text
    assert "The user lives in Europe/Berlin (currently UTC+1). Report every time" in text


def test_a_helper_with_a_cloud_computer_gets_the_box_section() -> None:
    text = helper(cloud_computer=True)

    assert "a desktop with a browser" in text and "/data/home" in text
    assert "your cloud computer's clock is set to that zone" in text


def test_a_computer_use_helper_with_atlas_chrome_is_told_where_its_browser_is() -> None:
    name_atlas_chrome()

    text = helper("computerUse", cloud_computer=False)

    assert "a Chrome on the user's own computer" in text
    assert "Take over gives the user that page beside the chat" in text


def test_a_computer_use_helper_with_a_cloud_computer_hears_nothing_of_atlas_chrome() -> None:
    name_cloud_computer()

    assert "a Chrome on the user's own computer" not in helper("computerUse", cloud_computer=True)


def test_a_routine_run_without_a_cloud_computer_is_told_it_has_none() -> None:
    text = helper("routineRun", cloud_computer=False, tools=tools_in("routine"))

    assert "a desktop with a browser" not in text
    assert "cloud computer's clock" not in text


def test_a_helper_is_never_pointed_at_a_route_order_it_lacks() -> None:
    text = helper(cloud_computer=False)

    assert "Finding a tool doesn't grant permission to use it." in text
    assert "route order" not in text


def test_a_blocked_fetch_falls_back_only_to_a_route_the_helper_has() -> None:
    without = helper(cloud_computer=False)
    with_shell = helper(cloud_computer=True)

    assert "the browser or curl" not in without and "with curl" not in without
    assert "say so in your final answer" in without
    assert "reading the same public page with curl is a normal fallback" in with_shell


def test_a_helper_without_a_mailbox_draft_tool_or_a_screen_hands_the_draft_back() -> None:
    readonly = helper(cloud_computer=False, readonly=True)
    executor = helper(cloud_computer=False)

    assert "the mail app's own UI" not in readonly
    assert "the parent saves it" in readonly
    assert "the parent saves it" in executor
    assert "SaveEmailDraft" not in executor


def test_background_runs_are_never_told_to_call_save_email_draft() -> None:
    from atlas.harness.background_run_text import brief_run, routine_run

    assert "SaveEmailDraft" not in routine_run(tools_in("routine"))
    assert "SaveEmailDraft" not in brief_run(tools_in("brief"))


def test_the_coordinator_is_never_told_of_a_cloud_computers_clock_it_lacks() -> None:
    text = build_system_prompt(
        kind=kind("coordinator"),
        trigger="job",
        model="deepseek-flash",
        started_at=STARTED,
        zone=ZoneInfo("Europe/Berlin"),
        tool_names=tools_in("coordinator"),
        surface="coordinator",
    )

    assert "cloud computer's clock" not in text
