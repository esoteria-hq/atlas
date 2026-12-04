"""How a sample user's connections, computer and run change the prompt's tools."""

import re

import pytest

from tests.prompt_command_cases import dump, prompt_and_tools


def test_a_connected_apps_skills_are_listed_only_when_its_id_is_passed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with_notion, _ = prompt_and_tools(dump(capsys, "--connected", "google,notion"))
    without, _ = prompt_and_tools(dump(capsys, "--connected", "google"))

    # A connector skill's description is the first an over-budget list cuts, so match its line.
    assert re.search(r"^- notion-create-page\b", with_notion, re.MULTILINE)
    assert "notion-create-page" not in without


def test_the_default_user_has_a_cloud_computer_and_a_search_key(
    capsys: pytest.CaptureFixture[str],
) -> None:
    prompt, tools = prompt_and_tools(dump(capsys))
    bare_prompt, bare_tools = prompt_and_tools(
        dump(capsys, "--no-cloud-computer", "--no-search-key")
    )

    no_cloud_computer = "This Atlas has no cloud computer yet"
    its_tools = '<namespace id="cloud-computer"'
    assert no_cloud_computer not in prompt and its_tools in prompt
    assert "WebSearch" in tools
    # With no cloud computer its namespace keeps CodingAgent alone, whose jobs then run on the Mac.
    assert no_cloud_computer in bare_prompt
    assert f'{its_tools} tools="CodingAgent"/>' in bare_prompt
    assert "an admin" not in bare_prompt
    assert "WebSearch" not in bare_tools


def test_a_subagent_is_given_its_types_tools_not_the_chats(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, tools = prompt_and_tools(dump(capsys, "--surface", "executor"))

    assert "SendToUser" not in tools
    assert "WebSearch" in tools
