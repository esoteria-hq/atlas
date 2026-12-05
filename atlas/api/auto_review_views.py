"""An Auto Review card (`auto_review.action`) as the user sees it: a title naming the app and what
the action does there ("Allow Atlas to make changes in HubSpot?"), the reviewer's
reason, the sentence Always allow would save, and the blocked action exactly as Allow once
carries it out, each argument of the call on its own line."""

import json
from typing import Any, cast

from atlas.api.contracts.approvals import ActionLine, AutoReviewBlock
from atlas.store import card_headings
from atlas.store.approvals import Card
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.reviewed_calls import COMMAND_TOOLS
from atlas.tool_names import current_name
from atlas.tools import action_cards, registry
from atlas.tools.auto_review_calls import site_of, works_the_computer
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER

# Where a checked tool acts, as the card's kind line names it, for a tool whose card doesn't.
_APPS = {
    "EditCrmRecord": "CRM",
    "EditCalendarEvent": "Calendar",
    "RunGoogleMethod": "Google",
    "RunMicrosoftMethod": "Microsoft",
    "UploadFile": "Files",
    "EditMacFiles": "Mac files",
    "CopyFromCloudComputer": "Mac files",
    "CreateFigmaComment": "Figma",
    "Task": "Subagent",
    "MessageSubagent": "Subagent",
    "UpdateRoutine": "Routines",
    "routine_manage": "Routines",
    "routine_schedule": "Routines",
    "UpdateSkill": "Skills",
    **{name: "Your computer" for name in DRIVES_THE_USERS_COMPUTER},
}

# What the action does, after "Allow Atlas to", for a tool that doesn't just change things in its
# app; `{app}` is where it acts.
_DOES = {
    "EditCalendarEvent": "change your calendar",
    "UploadFile": "save a file in your files",
    "EditMacFiles": "change files on your Mac",
    "CopyFromCloudComputer": "save a file on your Mac",
    "CreateFigmaComment": "comment in Figma",
    "CreateLinearComment": "comment in Linear",
    "Task": "start a Subagent",
    "MessageSubagent": "steer a Subagent",
    "Shell": "run a command on its cloud computer",
    "RunSkillHelper": "run a command on its cloud computer",
    "UpdateRoutine": "change a routine",
    "routine_schedule": "save a routine",
    "UpdateSkill": "save a skill",
    "Computer": "use an app on its cloud computer",
    **{name: "use an app on your computer" for name in DRIVES_THE_USERS_COMPUTER},
    "SendEmail": "send from {account}",
    "SendSlackMessage": "send from Slack",
    "SendIMessage": "send a text",
}
# Work on a computer whose own card already says what it does there ("Run a command on your PC",
# "Start a coding job on your Mac"), which the title says in the same words.
_AS_ITS_CARD_SAYS = frozenset({"RunComputerCommand", "CodingAgent"})


def auto_review_block(card: Card) -> AutoReviewBlock | None:
    if card.kind != "auto_review.action":
        return None
    payload = card.payload
    rule = payload.get("rule")
    return AutoReviewBlock(
        reason=str(payload["reason"]),
        rule=rule if isinstance(rule, str) and rule.strip() else None,
        review_failed=payload.get("review_failed") is True,
        app=_app(card),
        lines=_lines(card),
    )


def _lines(card: Card) -> list[ActionLine]:
    """The blocked call's lines: as its tool's own card shows them for work on the user's
    computer (`_AS_ITS_CARD_SAYS`), which leaves out how the call is made (the device's id), else
    each argument by its name."""
    tool = current_name(str(card.payload["tool"]))
    if tool in _AS_ITS_CARD_SAYS and (drawn := _drawn(card, tool)) is not None:
        return [ActionLine(label=label, value=value) for label, value, _was in drawn.lines]
    return [
        ActionLine(
            label=card_headings.action_words(name).capitalize() or name,
            value=value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
        )
        for name, value in dict(card.payload["arguments"]).items()
    ]


# What setting a saved routine going again does, including stored cards with the older action name.
_ROUTINE_STARTS = {
    "resume": "resume the routine {name}",
    "run": "run the routine {name} now",
    "run_now": "run the routine {name} now",
}


def auto_review_title(card: Card, routine: str | None = None) -> str:
    """The Auto Review card's title: what Atlas asks to do and where ("Allow Atlas to send from
    sam@acme.com?", "Allow Atlas to act on calendly.com?"). `routine` is the name of the routine a
    routine call sets going ("Allow Atlas to resume the routine “Monday read”?")."""
    tool = current_name(str(card.payload["tool"]))
    action = cast(dict[str, Any], card.payload.get("arguments") or {}).get("action")
    if (
        tool in {"UpdateRoutine", "routine_manage"}
        and isinstance(action, str)
        and action in _ROUTINE_STARTS
    ):
        does = _ROUTINE_STARTS[action].format(name=f"“{routine}”" if routine else "")
        return f"Allow Atlas to {' '.join(does.split())}?"
    if works_the_computer(tool) and tool not in _DOES:
        site = site_of(_evidence(card))
        does = f"act on {site}" if site else "act on a website"
    elif tool in _AS_ITS_CARD_SAYS and (drawn := _drawn(card, tool)) is not None:
        does = drawn.heading[:1].lower() + drawn.heading[1:]
    else:
        does = _DOES.get(tool, "make changes in {app}").format(
            app=_app(card), account=card.account or "your email"
        )
    return f"Allow Atlas to {does}?"


def _app(card: Card) -> str:
    """Where the blocked action acts: the app its tool's own card names (an RunAppAction's
    HubSpot or Copper, a custom MCP server's account), else the tool's place."""
    tool = current_name(str(card.payload["tool"]))
    if works_the_computer(tool) or tool in COMMAND_TOOLS:
        return "Cloud computer"
    drawn = _drawn(card, tool)
    app = drawn.app.strip() if drawn is not None else ""
    if app and app != "Action":
        return app
    family = registry.namespace_of(tool) or tool.split("_", 1)[0]
    return _APPS.get(tool) or PROVIDER_NAMES.get(family) or "Atlas"


def _drawn(card: Card, tool: str) -> action_cards.Drawn | None:
    """The blocked call as its tool's own card draws it (`action_cards`); None for a tool that
    declares no card."""
    declared = registry.action_card(tool)
    if declared is None:
        return None
    arguments = cast(dict[str, Any], card.payload.get("arguments") or {})
    return action_cards.drawn(declared, action_cards.Call(arguments, _evidence(card), {}))


def _evidence(card: Card) -> dict[str, Any]:
    evidence = card.payload.get("context")
    return cast(dict[str, Any], evidence) if isinstance(evidence, dict) else {}
