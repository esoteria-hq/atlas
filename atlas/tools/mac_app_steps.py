"""What a task's Apps calls (`toolsets.DRIVES_THE_USERS_COMPUTER`) answered, read back from its
steps: the computer an app call went to, and the element an input aims at. A step stored by a
tool's old name (`atlas.tool_names`) is read as its tool now. Apart from `mac_apps` so the Auto
Review gate reads it without the device line."""

import json
import os
from typing import Literal, cast

from atlas.store import devices as stored_devices
from atlas.tool_names import current_name, old_names
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.toolsets import DRIVES_THE_USERS_COMPUTER

# Each Apps tool by its name now and every old one, as a task's steps may name it.
_APP_STEPS = tuple(
    sorted(name for tool in DRIVES_THE_USERS_COMPUTER for name in (tool, *old_names(tool)))
)


def aimed_element(arguments: JsonObject, context: ToolContext) -> JsonObject | None:
    """The element an app input aims at, as the task's latest read of that app's state named it: the
    element of that snapshot, else the innermost under the point. Enriched with the app's name and
    bundle_id from that state read. None when none did."""
    for name, said in reversed(answered(context)):
        app = cast(JsonObject, said.get("app") or {})
        if current_name(name) != "ReadComputerAppState" or app.get("pid") != arguments.get("pid"):
            continue
        elements = cast(list[JsonObject], said.get("elements") or [])
        if "snapshot" in arguments:
            if said.get("snapshot") != arguments["snapshot"]:
                continue
            found = next((e for e in elements if e.get("id") == arguments.get("element")), None)
        else:
            under = [e for e in elements if _holds(e.get("frame"), arguments)]
            found = under[-1] if under else None
        if found is None:
            return None
        enriched: JsonObject = dict(found)
        if isinstance(app_name := app.get("name"), str) and app_name.strip():
            enriched["app"] = app_name.strip()
        if isinstance(bundle_id := app.get("bundle_id"), str) and bundle_id.strip():
            enriched["bundle_id"] = bundle_id.strip()
        return enriched
    return None


def aimed_app(arguments: JsonObject, context: ToolContext) -> JsonObject | None:
    """The app name and bundle_id for `arguments['pid']` from the task's completed app steps."""
    pid = arguments.get("pid")
    if not isinstance(pid, int):
        return None
    for _, said in reversed(answered(context)):
        candidates = (
            cast(list[JsonObject], said["apps"])
            if isinstance(said.get("apps"), list)
            else [cast(JsonObject, said["app"])]
            if isinstance(said.get("app"), dict)
            else []
        )
        for app in candidates:
            if app.get("pid") != pid:
                continue
            out: JsonObject = {}
            if isinstance(name := app.get("name"), str) and name.strip():
                out["app"] = name.strip()
            if isinstance(bundle_id := app.get("bundle_id"), str) and bundle_id.strip():
                out["bundle_id"] = bundle_id.strip()
            if out:
                return out
    return None


def _holds(frame: object, arguments: JsonObject) -> bool:
    try:
        box = cast(JsonObject, frame)
        x, y = float(arguments["x"]), float(arguments["y"])
        return box["x"] <= x < box["x"] + box["width"] and box["y"] <= y < box["y"] + box["height"]
    except (KeyError, TypeError, ValueError):
        return False


def answered(context: ToolContext) -> list[tuple[str, JsonObject]]:
    """The task's app calls that answered, oldest first: each tool's name, as the step stored it,
    and what it said."""
    if context.run_state.task is None:
        return []
    steps: list[tuple[str, JsonObject]] = []
    for name, output in context.database.execute(
        "SELECT name, output FROM task_steps WHERE task_id=? AND name IN"
        f" ({','.join('?' * len(_APP_STEPS))}) AND status='completed' ORDER BY rowid",
        (context.run_state.task.id, *_APP_STEPS),
    ):
        try:
            said: object = json.loads(output or "")
        except ValueError:
            continue
        if isinstance(said, dict):
            steps.append((name, cast(JsonObject, said)))
    return steps


def pinned(context: ToolContext) -> str | None:
    """The computer that answered the task's first app call, when one did: every later call goes
    there, since an app's `pid` names it on that computer alone."""
    return next(
        (
            device
            for _, said in answered(context)
            if isinstance(device := said.get("machineId"), str)
        ),
        None,
    )


def device_platform(context: ToolContext) -> Literal["macos", "windows", "linux"]:
    """The platform of the computer the task's app calls go to; macos when none is pinned."""
    device_id = pinned(context)
    for device in stored_devices.listed(context.database):
        if device.id == device_id and device.platform in ("macos", "windows", "linux"):
            return device.platform
    return "macos"


def click_needs_approval(name: str, context: ToolContext) -> str | None:
    """Why a named click waits on the user's approval, whatever a review would say. A paired
    request needs a decision per change; a single one waits only when switched on."""
    call_id = context.run_state.tool_call_id
    if (
        name == "ClickInComputerApp"
        and context.run.in_compose
        and call_id.startswith("named_control_")
        and (
            call_id.startswith("named_control_pair_")
            or os.getenv("ATLAS_VOICE_CONFIRM_NAMED_CLICKS") == "1"
        )
    ):
        return "This voice click needs your approval. Check the app and control first."
    return None


def device_on_card(tool: str, context: ToolContext) -> str | None:
    """The device a reviewed action's card names: a spoken click's own when none was reviewed."""
    reviewed = context.action.reviewed_device_id
    if context.run.in_compose and tool == "ClickInComputerApp":
        return reviewed or pinned(context)
    return reviewed
