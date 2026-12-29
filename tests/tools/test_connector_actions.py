"""Every tool that works through one of the user's connections declares its row on its account's
page, and its row agrees with what the code checks."""

from atlas.tools.registry import (
    registered_names,
    row_of,
)
from atlas.tools.tool_effects import changes_something


def test_a_row_that_only_reads_is_for_a_tool_that_changes_nothing() -> None:
    for name in registered_names():
        words = row_of(name)
        if words is not None and changes_something(name):
            assert words[1] != "reads", name
