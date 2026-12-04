"""The prompt command's arguments, summary and profile isolation."""

import os
from contextlib import closing

import pytest

from atlas.cli import main
from atlas.store.connections import list_connections
from atlas.store.db import connect
from tests.prompt_command_cases import dump


def test_an_unknown_app_id_fails_naming_the_ids_there_are(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as refused:
        main(["prompt", "--connected", "google,Google Workspace"])

    said = capsys.readouterr().err
    assert refused.value.code == 2
    assert "'Google Workspace'" in said
    assert "hubspot" in said and "slack" in said


def test_the_summary_alone_gives_each_sections_size_and_the_tool_lists(
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = dump(capsys, "--summary", "--model", "deepseek-flash")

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

    dump(capsys, "--summary")

    assert os.environ["ATLAS_HOME"] == home
    assert os.environ.get("TAVILY_API_KEY") == search_key
    with closing(connect()) as database:
        assert list_connections(database) == []
