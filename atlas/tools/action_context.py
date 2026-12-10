"""Attach live target facts to consequential actions before their scope decision
(docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md)."""

from dataclasses import replace

from atlas.config import has_cloud_computer
from atlas.tools.no_cloud_computer import NO_CLOUD_COMPUTER, no_computer_for_commands
from atlas.tools.registry import JsonObject, ToolContext

# TypeIntoElement with a line break presses Enter: browser-use types it so.
PRESSES_A_BUTTON = frozenset({"ClickElement", "ClickPoint", "PressKey", "TypeIntoElement"})


class Refused(Exception):
    """The inspector won't look at the call's target: the call names no target the task has seen, or
    the cloud computer refuses the look. Its message is the call's refusal."""


async def with_live_evidence(
    name: str, args: JsonObject, context: ToolContext
) -> ToolContext | str:
    """Attach current target facts before scope review; an unavailable inspector refuses, and
    so does a profile with no cloud computer, which holds no target: the call can't run, and the
    refusal says what to do instead."""
    if name not in {
        "AnswerPageDialog",
        "ClickElement",
        "DragElement",
        "ClickPoint",
        "DragPoint",
        "FetchPageFile",
        "TypeIntoElement",
        "SelectOption",
        "PressKey",
        "AttachFileToElement",
        "Computer",
        "OpenCloudComputerApp",
        "Shell",
    }:
        return context
    if name == "Shell" and not has_cloud_computer():
        return no_computer_for_commands(context.database)
    if context.services.cloud_computer is None:
        return NO_CLOUD_COMPUTER
    if context.decision.inspect_action is None:
        return context if name == "Shell" else "No live target inspector is connected."
    try:
        evidence = await context.decision.inspect_action(name, args, context)
    except Refused as error:
        return str(error)
    inspected = replace(
        context,
        action=replace(
            context.action,
            action_evidence=evidence.get("context"),
            expected_evidence=str(evidence["digest"]) if "digest" in evidence else None,
        ),
    )
    if (
        name in PRESSES_A_BUTTON
        and not (name in {"ClickElement", "ClickPoint"} and args.get("mode") == "hover")
        and (inspected.action.action_evidence or {}).get("sends") is True
    ):
        return replace(inspected, action=replace(inspected.action, review_required=True))
    return inspected
