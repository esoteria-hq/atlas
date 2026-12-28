"""The prompt command's arguments, summary and profile isolation."""

import os
from contextlib import closing

import pytest

from atlas.store.connections import list_connections
from atlas.store.db import connect
from tests.prompt_command_cases import dump


def test_the_dump_leaves_the_profiles_own_home_as_it_was(
    capsys: pytest.CaptureFixture[str],
) -> None:
    home, search_key = os.environ["ATLAS_HOME"], os.environ.get("TAVILY_API_KEY")

    dump(capsys, "--summary")

    assert os.environ["ATLAS_HOME"] == home
    assert os.environ.get("TAVILY_API_KEY") == search_key
    with closing(connect()) as database:
        assert list_connections(database) == []
