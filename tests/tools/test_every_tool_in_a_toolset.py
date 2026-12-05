"""Every registered tool is listed in some toolset (`atlas/tools/toolsets.py`), or a run is never
offered it; the only ones no toolset lists are named below with why."""

from atlas.tools.discovery import BRIDGES
from atlas.tools.registry import registered_names
from atlas.tools.toolsets import TOOLSETS

# The tools no toolset lists, each with why a run still has it or never should.
NOT_LISTED = dict.fromkeys(
    BRIDGES, "a bridge every run's assembled tools carry beside its toolset (discovery.assemble)"
)


def test_every_registered_tool_is_in_a_toolset() -> None:
    listed = {name for toolset in TOOLSETS for name in TOOLSETS[toolset]}
    unlisted = sorted(registered_names() - listed - NOT_LISTED.keys())
    assert unlisted == [], (
        f"No toolset lists {unlisted}, so no run is offered them: add each to the toolset of every "
        "kind of run that should have it in atlas/tools/toolsets.py, or, for a tool no run takes, "
        "to NOT_LISTED in this test with why."
    )


def test_every_tool_held_back_is_still_registered() -> None:
    assert sorted(NOT_LISTED.keys() - registered_names()) == [], (
        "NOT_LISTED names a tool that no longer registers: delete its line."
    )
