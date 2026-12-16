"""Subagent media tool manifests: executor, clone, and knowledgeWork get GenerateImage,
GenerateVideo, and GenerateAudio; readonly manifests and computerUse withhold all three."""

import pytest

from atlas.tools import subagent_types
from atlas.tools.registry import registered_names, subagent_manifest
from atlas.tools.toolsets import tools_in

MEDIA_GENERATION_TOOLS = frozenset({"GenerateImage", "GenerateVideo", "GenerateAudio"})


@pytest.mark.parametrize("subagent_type", ["executor", "clone", "knowledgeWork"])
def test_work_subagents_include_all_media_generation_tools(subagent_type: str) -> None:
    manifest = subagent_manifest(subagent_type)  # pyright: ignore[reportArgumentType] - tests parametrize Literal names as strings

    assert manifest.gives >= MEDIA_GENERATION_TOOLS


@pytest.mark.parametrize("subagent_type", ["executor", "clone", "knowledgeWork"])
def test_readonly_subagents_withhold_all_media_generation_tools(subagent_type: str) -> None:
    manifest = subagent_manifest(subagent_type, readonly=True)  # pyright: ignore[reportArgumentType] - tests parametrize Literal names as strings

    assert not (MEDIA_GENERATION_TOOLS & manifest.gives)
    for tool in MEDIA_GENERATION_TOOLS:
        assert "changes nothing" in (manifest.reason(tool) or ""), (subagent_type, tool)


@pytest.mark.parametrize(
    "subagent_type",
    ["computerUse", "userComputerUse", "watchVideo", "videoReview", "listenAudio"],
)
def test_specialized_and_screen_subagents_do_not_get_media_generation_tools(
    subagent_type: str,
) -> None:
    manifest = subagent_manifest(subagent_type)  # pyright: ignore[reportArgumentType] - tests parametrize Literal names as strings

    assert not (MEDIA_GENERATION_TOOLS & manifest.gives)
    for tool in MEDIA_GENERATION_TOOLS:
        assert manifest.reason(tool), (subagent_type, tool)


def test_no_registered_tool_is_unplaced() -> None:
    assert subagent_types.unplaced(registered_names()) == frozenset()


def test_chat_and_child_toolsets_offer_media_generation_but_readonly_toolsets_do_not() -> None:
    for toolset in ("chat", "child"):
        assert set(tools_in(toolset)) >= MEDIA_GENERATION_TOOLS, toolset
    for readonly_toolset in ("routine_dry_run", "proactive_researcher"):
        assert not (MEDIA_GENERATION_TOOLS & set(tools_in(readonly_toolset))), readonly_toolset
