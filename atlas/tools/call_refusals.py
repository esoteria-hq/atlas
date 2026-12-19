"""Call-time and disclosure refusals for clone, readonly, and sealed runs."""

from __future__ import annotations

from atlas import config
from atlas.store import devices as stored_devices
from atlas.tools.declarations import registered_names
from atlas.tools.subagent_types import (
    BACKGROUND_TYPES,
    SUBAGENT_TYPES,
    BackgroundType,
    Manifest,
    SubagentType,
    manifests,
    readonly_manifest,
)
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_effects import changes_something
from atlas.tools.toolsets import CALL_DYNAMIC_TOOL, GET_DYNAMIC_TOOLS, tools_in

COMMAND_TOOLS = frozenset({"Shell", "AwaitShell"})


def subagent_manifest(
    subagent_type: SubagentType | BackgroundType, *, readonly: bool = False
) -> Manifest:
    """The tools a Subagent of `subagent_type` gets of every registered tool, and why it lacks each
    of the rest (`subagent_types`). A `readonly` one also lacks every tool that changes something
    (`changes_something`) or leaves something behind outside its own notes."""
    manifest = manifests(registered_names())[subagent_type]
    if subagent_type == "proactiveResearcher":
        return readonly_manifest(manifest, changes_something, allow_shell=False)
    return readonly_manifest(manifest, changes_something) if readonly else manifest


def _clone_refusal(context: ToolContext, name: str) -> str | None:
    """Enforce a clone Subagent's manifest at call time so its frozen tools stay byte-identical to
    the parent's for prompt-cache sharing while withholding forbidden tools deterministically."""
    task = context.run_state.task
    if (
        task is None
        or task.subagent_type != "clone"
        or name in (GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL)
    ):
        return None
    manifest = subagent_manifest("clone", readonly=bool(task.readonly))
    if name not in manifest.gives:
        reason = manifest.reason(name) or "This tool is not permitted for a clone Subagent."
        return (
            f"{name} is not permitted for a clone Subagent: {reason} "
            "Do not abort the task: continue completing your assignment with your available "
            "tools and report your results back in your final message."
        )
    if name in COMMAND_TOOLS and not (
        config.has_cloud_computer()
        or bool(stored_devices.with_connector(context.database, "mac_commands"))
    ):
        return f"{name} is not available here: no cloud computer or Mac shell is connected."
    return None


def _readonly_refusal(context: ToolContext, name: str) -> str | None:
    """Enforce a readonly run's manifest at call time, even for direct concrete calls."""
    task = context.run_state.task
    if (
        task is None
        or not task.readonly
        or task.subagent_type == "clone"
        or name in (GET_DYNAMIC_TOOLS, CALL_DYNAMIC_TOOL)
    ):
        return None
    if task.subagent_type in SUBAGENT_TYPES or task.subagent_type in BACKGROUND_TYPES:
        manifest = subagent_manifest(task.subagent_type, readonly=True)
        if name not in manifest.gives:
            reason = manifest.reason(name) or "This tool is not permitted for a readonly Subagent."
            return f"{name} is not permitted for a readonly Subagent: {reason}"
        return None
    if changes_something(name):
        return f"{name} is not permitted for a readonly run."
    return None


def call_refusal(context: ToolContext, name: str) -> str | None:
    """Refusal reason for a clone or readonly subagent calling `name`, or None if permitted."""
    return _clone_refusal(context, name) or _readonly_refusal(context, name)


def sealed_refusal(context: ToolContext, name: str) -> str | None:
    """Refusal reason when a sealed run forbids `name`, or None if permitted."""
    kind = context.run.kind
    if not kind.sealed:
        return None
    toolset = kind.toolset
    if name not in {*tools_in(toolset), GET_DYNAMIC_TOOLS}:
        return f"This run only permits its own tools ({toolset})."
    if toolset == "financial" and changes_something(name):
        return "Financial research only permits its checked read capabilities."
    return None


def disclosure_refused(context: ToolContext, name: str) -> bool:
    """Whether sealed, clone, or readonly manifest rules forbid disclosing `name` in `context`."""
    return sealed_refusal(context, name) is not None or call_refusal(context, name) is not None
