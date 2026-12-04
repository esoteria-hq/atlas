"""Attach live target facts to consequential actions before their scope decision. A website click,
pixel click, key press or typing whose live target presses a button reading as a send (the cloud
computer's own word check, `sends` in its evidence) waits on the website send card instead of
being made (docs/adr/2026-10-10-a-browser-send-is-parked-until-the-rep-approves.md)."""

from dataclasses import replace

from atlas.tools.no_cloud_computer import NO_CLOUD_COMPUTER, no_computer_for_commands
from atlas.tools.registry import JsonObject, ToolContext

# The website inputs that press a button (typing, with a line break: browser-use types it as
# Enter), which a send's card holds instead (`action_review.prepare` parks the page by the button
# they press).
PRESSES_A_BUTTON = frozenset({"ClickElement", "ClickPoint", "PressKey", "TypeIntoElement"})


class Refused(Exception):
    """The inspector won't look at the call's target: the call names no target the task has
    seen, or the cloud computer refuses the look. Its message is the call's refusal."""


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
    if context.cloud_computer is None:
        return no_computer_for_commands(context.database) if name == "Shell" else NO_CLOUD_COMPUTER
    if context.inspect_action is None:
        # A command's files help its check; without an inspector it is judged as written.
        return context if name == "Shell" else "No live target inspector is connected."
    try:
        evidence = await context.inspect_action(name, args, context)
    except Refused as error:
        # Refused as the action itself would be refused: the look meets the same page.
        return str(error)
    inspected = replace(
        context,
        action_evidence=evidence.get("context"),
        expected_evidence=str(evidence["digest"]) if "digest" in evidence else None,
    )
    if (
        name in PRESSES_A_BUTTON
        and not (name in {"ClickElement", "ClickPoint"} and args.get("mode") == "hover")
        and (inspected.action_evidence or {}).get("sends") is True
    ):
        return replace(inspected, review_required=True)
    return inspected
