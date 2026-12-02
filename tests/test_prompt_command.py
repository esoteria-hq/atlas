"""`atlas prompt`: the system prompt and tools a kind of run sends the model, for a sample user
built in a throwaway home, with each section's size."""

import json
import os
import re
from contextlib import closing

import pytest

from atlas.cli import main
from atlas.store.connections import list_connections
from atlas.store.db import connect


def _dump(capsys: pytest.CaptureFixture[str], *args: str) -> str:
    main(["prompt", *args])
    return capsys.readouterr().out


def _prompt_and_tools(out: str) -> tuple[str, list[str]]:
    """The dump's system prompt and the names of the tools it lists as sent."""
    prompt = out.split("=== System prompt", 1)[1].split("\n", 1)[1].split("=== Tools", 1)[0]
    tools = out.split("=== Tools", 1)[1].split("\n", 1)[1].split("=== Summary", 1)[0]
    return prompt, [tool["name"] for tool in json.loads(tools)]


def test_a_connected_apps_skills_are_listed_only_when_its_id_is_passed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with_notion, _ = _prompt_and_tools(_dump(capsys, "--connected", "google,notion"))
    without, _ = _prompt_and_tools(_dump(capsys, "--connected", "google"))

    # A connector skill's description is the first an over-budget list cuts, so match its line.
    assert re.search(r"^- notion-create-page\b", with_notion, re.MULTILINE)
    assert "notion-create-page" not in without


def test_an_unknown_app_id_fails_naming_the_ids_there_are(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as refused:
        main(["prompt", "--connected", "google,Google Workspace"])

    said = capsys.readouterr().err
    assert refused.value.code == 2
    assert "'Google Workspace'" in said
    assert "hubspot" in said and "slack" in said


def test_the_default_user_has_a_cloud_computer_and_a_search_key(
    capsys: pytest.CaptureFixture[str],
) -> None:
    prompt, tools = _prompt_and_tools(_dump(capsys))
    bare_prompt, bare_tools = _prompt_and_tools(
        _dump(capsys, "--no-cloud-computer", "--no-search-key")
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
    _, tools = _prompt_and_tools(_dump(capsys, "--surface", "executor"))

    assert "SendToUser" not in tools
    assert "WebSearch" in tools


def test_the_summary_alone_gives_each_sections_size_and_the_tool_lists(
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = _dump(capsys, "--summary", "--model", "deepseek-flash")

    assert "=== System prompt" not in out
    assert "deepseek-flash" in out
    assert "## Who you are" in out
    assert "<agent_skills>" in out
    assert "Tool list (" in out
    assert "four characters a token" in out


def test_an_unknown_model_fails_naming_the_models_there_are(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as refused:
        main(["prompt", "--model", "gpt-9"])

    said = capsys.readouterr().err
    assert refused.value.code == 2
    assert "'gpt-9'" in said and "deepseek-flash" in said


def test_the_dump_leaves_the_profiles_own_home_as_it_was(
    capsys: pytest.CaptureFixture[str],
) -> None:
    home, search_key = os.environ["ATLAS_HOME"], os.environ.get("TAVILY_API_KEY")

    _dump(capsys, "--summary")

    assert os.environ["ATLAS_HOME"] == home
    assert os.environ.get("TAVILY_API_KEY") == search_key
    with closing(connect()) as database:
        assert list_connections(database) == []


@pytest.mark.parametrize(
    "surface",
    [
        "compose",
        "discussion",
        "wake",
        "connection_assessment",
        "first_discovery",
        "routine",
        "openItemCheck",
        "brief",
        "round",
        "coordinator",
        "financial",
        "rolodex",
        "tidy_up",
        "computerUse",
    ],
)
def test_every_kind_of_run_builds_its_prompt_and_tools(
    capsys: pytest.CaptureFixture[str], surface: str
) -> None:
    prompt, tools = _prompt_and_tools(_dump(capsys, "--surface", surface))

    assert prompt.strip() and tools
