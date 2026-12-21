"""An Auto Review card (`auto_review.action`) as the user sees it."""

import json
from typing import Any, cast

from atlas.api.contracts.approval_actions import ActionLine
from atlas.api.contracts.approvals import AutoReviewBlock
from atlas.store import card_headings
from atlas.store.approvals import Card
from atlas.store.connections import PROVIDER_NAMES
from atlas.store.reviewed_calls import COMMAND_TOOLS, on_the_cloud_computer
from atlas.tool_names import current_name
from atlas.tools import action_cards, file_write_review, registry
from atlas.tools.auto_review_calls import site_of, works_the_computer
from atlas.tools.auto_review_payloads import human_size, summarize_blobs
from atlas.tools.registry import ReviewFailure
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER, DRIVES_THE_USERS_SCREEN
from atlas.tools.wording import counted

_APPS = {
    "EditCrmRecord": "CRM",
    "EditCalendarEvent": "Calendar",
    "RunGoogleMethod": "Google",
    "RunMicrosoftMethod": "Microsoft",
    "UploadFile": "Files",
    "EditComputerFiles": "Computer files",
    "CopyFromCloudComputer": "Mac files",
    "CreateFigmaComment": "Figma",
    "Task": "Subagent",
    "MessageSubagent": "Subagent",
    "UpdateRoutine": "Routines",
    "routine_manage": "Routines",
    "routine_schedule": "Routines",
    "UpdateSkill": "Skills",
    "WebFetch": "Web",
    "WebSearch": "Web",
    **{name: "Your computer" for name in DRIVES_THE_USERS_COMPUTER},
}

_DOES = {
    "EditCalendarEvent": "change your calendar",
    "UploadFile": "save a file in your files",
    "EditComputerFiles": "change files on your computer",
    "CopyFromCloudComputer": "save a file on your Mac",
    "CreateFigmaComment": "comment in Figma",
    "CreateLinearComment": "comment in Linear",
    "Task": "start a Subagent",
    "MessageSubagent": "steer a Subagent",
    "Shell": "run a command on its cloud computer",
    "RunSkillHelper": "run a command on its cloud computer",
    "WriteFile": "write a file on its cloud computer",
    "UpdateRoutine": "change a routine",
    "routine_schedule": "save a routine",
    "UpdateSkill": "save a skill",
    "Computer": "use an app on its cloud computer",
    **{name: "use an app on your computer" for name in DRIVES_THE_USERS_COMPUTER},
    **{name: "control your screen" for name in DRIVES_THE_USERS_SCREEN},
    "SendEmail": "send from {account}",
    "SendSlackMessage": "send from Slack",
    "SendIMessage": "send a text",
    "WebSearch": "search the web",
}
_AS_ITS_CARD_SAYS = frozenset({"RunComputerCommand", "CodingAgent"})

_WHY_FAILED: dict[ReviewFailure, str] = {
    "timed_out": "Its model didn't answer in time.",
    "model_busy": "Its model was busy.",
    "used_up_today": "Its model's free calls for today are used up.",
    "allowance_used_up": (
        "Your free week's AI allowance is used up. Start a plan and Auto Review checks again."
    ),
    "model_unavailable": "Its model isn't set up to take calls.",
    "model_error": "The call to its model failed.",
    "unreadable": "Its model's answer wasn't a verdict Atlas could read.",
}


def auto_review_block(card: Card) -> AutoReviewBlock | None:
    if card.kind != "auto_review.action":
        return None
    payload = card.payload
    rule = payload.get("rule")
    return AutoReviewBlock(
        reason=str(payload["reason"]),
        rule=rule if isinstance(rule, str) and rule.strip() else None,
        review_failed=payload.get("review_failed") is True,
        why_failed=_WHY_FAILED[payload["failure"]]
        if payload.get("failure") in _WHY_FAILED
        else None,
        app=_app(card),
        site=_site(card),
        lines=_lines(card),
    )


def _lines(card: Card) -> list[ActionLine]:
    tool = current_name(str(card.payload["tool"]))
    if (
        tool == "WriteFile"
        and (target := file_write_review.inspect_write(dict(card.payload["arguments"]))) is not None
    ):
        return _write_file_lines(target)
    if tool in DRIVES_THE_USERS_SCREEN or tool in _COMPUTER_INPUT_VERBS:
        return _screen_lines(tool, dict(card.payload["arguments"]), _evidence(card))
    if tool in _AS_ITS_CARD_SAYS and (drawn := _drawn(card, tool)) is not None:
        return [ActionLine(label=label, value=value) for label, value, _was in drawn.lines]
    summarized = summarize_blobs(dict(card.payload["arguments"]))
    return [
        ActionLine(
            label=card_headings.action_words(name).capitalize() or name,
            value=value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
        )
        for name, value in summarized.items()
    ]


def _screen_target(evidence: dict[str, Any]) -> dict[str, Any]:
    raw = evidence.get("target")
    return cast(dict[str, Any], raw) if isinstance(raw, dict) else {}


def _screen_detail_line(
    tool: str, arguments: dict[str, Any], *, has_lines: bool
) -> ActionLine | None:
    for tools, arg, label in (
        ({"PressKeyOnComputerScreen", "PressKeyInComputerApp"}, "key", "Key"),
        ({"TypeOnComputerScreen", "TypeInComputerApp"}, "text", "Text"),
        ({"PerformComputerAppAction"}, "action", "Action"),
    ):
        if tool in tools and isinstance(arguments.get(arg), str):
            return ActionLine(label=label, value=str(arguments[arg]))
    if tool == "SetComputerAppValue" and arguments.get("value") is not None:
        return ActionLine(label="Value", value=str(arguments["value"]))
    if has_lines:
        return None
    x, y = arguments.get("x"), arguments.get("y")
    if isinstance(x, (int, float)) and isinstance(y, (int, float)):
        return ActionLine(label="Location", value=f"({x:g}, {y:g})")
    sx, sy = arguments.get("start_x"), arguments.get("start_y")
    ex, ey = arguments.get("end_x"), arguments.get("end_y")
    if all(isinstance(v, (int, float)) for v in (sx, sy, ex, ey)):
        return ActionLine(label="Path", value=f"({sx:g}, {sy:g}) to ({ex:g}, {ey:g})")
    return None


def _screen_lines(
    tool: str, arguments: dict[str, Any], evidence: dict[str, Any]
) -> list[ActionLine]:
    lines: list[ActionLine] = []
    step = arguments.get("step")
    if isinstance(step, str) and step.strip():
        lines.append(ActionLine(label="Action", value=step.strip()))
    target = _screen_target(evidence)
    app = target.get("app")
    if isinstance(app, str) and app.strip():
        lines.append(ActionLine(label="App", value=app.strip()))
    control = target.get("title") or target.get("description")
    if isinstance(control, str) and control.strip():
        lines.append(ActionLine(label="Control", value=control.strip()))
    if (detail := _screen_detail_line(tool, arguments, has_lines=bool(lines))) is not None:
        lines.append(detail)
    return lines


def _write_file_lines(target: file_write_review.FileWriteTarget) -> list[ActionLine]:
    if target.binary:
        return [
            ActionLine(label="File", value=target.path),
            ActionLine(label="Type", value=target.media_type or "application/octet-stream"),
            ActionLine(
                label="Size",
                value=(
                    f"{human_size(target.size_bytes)} ({counted(target.size_bytes, 'byte')})"
                    if target.size_bytes >= 1024
                    else counted(target.size_bytes, "byte")
                ),
            ),
            ActionLine(label="SHA-256", value=target.sha256[:12]),
        ]
    preview, _ = file_write_review.bounded_preview(target.preview)
    lines = [
        ActionLine(label="File", value=target.path),
        ActionLine(label="Size", value=counted(target.size_bytes, "byte")),
    ]
    if preview:
        lines.append(ActionLine(label="Preview", value=preview))
    return lines


_ROUTINE_STARTS = {
    "resume": "resume the routine {name}",
    "run": "run the routine {name} now",
    "run_now": "run the routine {name} now",
}


_COMPUTER_INPUT_VERBS = {
    "ClickComputerScreen": "click in {app}",
    "DragComputerScreen": "drag in {app}",
    "PressKeyOnComputerScreen": "press a key in {app}",
    "TypeOnComputerScreen": "type in {app}",
    "ClickInComputerApp": "click in {app}",
    "DragInComputerApp": "drag in {app}",
    "PressKeyInComputerApp": "press a key in {app}",
    "TypeInComputerApp": "type in {app}",
    "SetComputerAppValue": "fill a field in {app}",
    "PerformComputerAppAction": "act in {app}",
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
    if tool == "WebFetch":
        site = _site(card)
        does = f"read a page on {site}" if site else "read a web page"
    elif tool == "Computer" and (site := _site(card)):
        does = f"act on {site}"
    elif (
        tool in _COMPUTER_INPUT_VERBS
        and isinstance(screen_app := _screen_target(_evidence(card)).get("app"), str)
        and screen_app.strip()
    ):
        does = _COMPUTER_INPUT_VERBS[tool].format(app=screen_app.strip())
    elif works_the_computer(tool) and tool not in _DOES:
        site = _site(card)
        does = f"act on {site}" if site else "act on a website"
    elif tool in _AS_ITS_CARD_SAYS and (drawn := _drawn(card, tool)) is not None:
        does = drawn.heading[:1].lower() + drawn.heading[1:]
    else:
        does = _DOES.get(tool, "make changes in {app}").format(
            app=_app(card), account=card.account or "your email"
        )
    return f"Allow Atlas to {does}?"


def _app(card: Card) -> str:
    tool = current_name(str(card.payload["tool"]))
    if tool in DRIVES_THE_USERS_SCREEN or tool in _COMPUTER_INPUT_VERBS:
        app = _screen_target(_evidence(card)).get("app")
        if isinstance(app, str) and app.strip():
            return app.strip()
        return "Your computer"
    if works_the_computer(tool) or tool in COMMAND_TOOLS or on_the_cloud_computer(tool):
        return "Cloud computer"
    drawn = _drawn(card, tool)
    app = drawn.app.strip() if drawn is not None else ""
    if app and app != "Action":
        return app
    family = registry.namespace_of(tool) or tool.split("_", 1)[0]
    return _APPS.get(tool) or PROVIDER_NAMES.get(family) or "Atlas"


def _drawn(card: Card, tool: str) -> action_cards.Drawn | None:
    declared = registry.action_card(tool)
    if declared is None:
        return None
    arguments = cast(dict[str, Any], card.payload.get("arguments") or {})
    return action_cards.drawn(declared, action_cards.Call(arguments, _evidence(card), {}))


def _evidence(card: Card) -> dict[str, Any]:
    evidence = card.payload.get("context")
    return cast(dict[str, Any], evidence) if isinstance(evidence, dict) else {}


def _site(card: Card) -> str | None:
    arguments = cast(dict[str, Any], card.payload.get("arguments") or {})
    return site_of(arguments) or site_of(_evidence(card))
