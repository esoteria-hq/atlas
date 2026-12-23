"""The Apps tools (`toolsets.DRIVES_THE_USERS_COMPUTER`): one app on the user's own computer
driven in the background through Atlas there (the connector Apps), each call one ask over the
device line that the desktop answers with a Helper command (`atlas/api/contracts/mac_apps.py`,
desktop/native/contract.md). A live Compose press or a chat's userComputerUse Subagent may use them
(docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md). Compose
uses the Mac the user pressed on. Chat starts on the last computer used. Later calls stay
on that computer since an app's `pid` only names it there."""

import json
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from pydantic import BaseModel, Field

from atlas import authority, files_computer
from atlas.devices.devices import Refused
from atlas.pictures import Picture
from atlas.tools import compose_control
from atlas.tools.arguments import text
from atlas.tools.mac_app_permission import FIND_IT_FIRST, USES_AN_APP, app_of, still_allowed
from atlas.tools.mac_app_steps import pinned
from atlas.tools.on_the_mac import ask_mac, on_mac, used_last, wait_a_while
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    EmptyParams,
    JsonObject,
    LookFailed,
    OnTheMac,
    Step,
    ToolContext,
    Words,
    register,
    schema_from_model,
    tool_error,
)
from atlas.tools.services import Device, DeviceAnswer
from atlas.tools.status_line import on_your
from atlas.tools.toolsets import USERS_APPS
from atlas.tools.untrusted import FROM_OTHERS

# A little past the desktop's own longest wait on its Helper (a minute, desktop/src/main/helper/
# client.ts), so this only ends a call when the desktop itself is stuck.
_ANSWER_S = 65
_CANVAS = (1280, 800)
_WINDOW_PICTURE = (
    "This is one window of an app on the user's own computer, drawn at the top-left of a "
    "1280×800 canvas; the rest is black. When your answer points at something, give its canvas "
    "pixel coordinates as (x, y) from the top-left. "
)
_LOOK_AGAIN = " Look again with LookAtComputerApp or ReadComputerAppState to see what it changed."
_VIA = {
    "ax": "through the app's accessibility interface",
    "ax_press": "by pressing it through the app's accessibility interface",
    "ax_focus": "by focusing it through the app's accessibility interface",
    "ax_menu": "by opening its menu through the app's accessibility interface",
    "events": "as events sent to the app, which it may not have taken",
}


@dataclass(frozen=True)
class _Field:
    kind: type[Any] | tuple[type[Any], ...]
    words: str
    choices: tuple[str, ...] = ()


def _integer() -> _Field:
    return _Field(int, "a whole number")


def _number() -> _Field:
    return _Field((int, float), "a number")


def _string(*choices: str) -> _Field:
    return _Field(str, "text", choices)


def _boolean() -> _Field:
    return _Field(bool, "true or false")


# Between a named press's readings of an app that shows no change yet.
_SETTLES_S = 0.3
_PID_DESC = "The app's pid, from ListComputerApps or FindComputerApp. Required."
_WINDOW_DESC = "A window's id from ReadComputerAppState; default the app's focused window."
_ELEMENT_DESC = "An element's id from the app's latest ReadComputerAppState."
_SNAPSHOT_DESC = "The snapshot of that ReadComputerAppState, which the element id belongs to."
_X_DESC = "A canvas pixel, 0 to 1279 from the left, as the latest screenshot shows it."
_Y_DESC = "A canvas pixel, 0 to 799 from the top, as the latest screenshot shows it."
_BUTTON_DESC = "Default left."
_STEP_DESC = (
    "Short plain-English description of what this action is for, shown in activity and approval "
    "cards (e.g. 'Open English playlist in Spotify')."
)
MouseButton = Literal["left", "right", "middle"]

_PID = _integer()
_WINDOW = _integer()
_ELEMENT = _integer()
_SNAPSHOT = _string()
_X = _number()
_Y = _number()
_BUTTON = _string("left", "right", "middle")
_AIM = {"element": _ELEMENT, "snapshot": _SNAPSHOT, "x": _X, "y": _Y}


class _AimParams(BaseModel):
    element: int | None = Field(default=None, description=_ELEMENT_DESC)
    snapshot: str | None = Field(default=None, description=_SNAPSHOT_DESC)
    x: float | None = Field(default=None, description=_X_DESC)
    y: float | None = Field(default=None, description=_Y_DESC)


class FindComputerAppParams(BaseModel):
    name: str | None = Field(default=None, description="The app's name, such as Notes.")
    bundle_id: str | None = Field(
        default=None,
        description="Its bundle id, such as com.apple.Notes; on Windows, its program's file name, "
        "such as notepad.exe.",
    )
    launch: bool | None = Field(default=None, description="Open it when it isn't running.")


class ReadComputerAppStateParams(BaseModel):
    pid: int = Field(description=_PID_DESC)
    window: int | None = Field(default=None, description=_WINDOW_DESC)
    menus: bool | None = Field(default=None, description="The menu bar's items too.")


class LookAtComputerAppParams(BaseModel):
    pid: int = Field(description=_PID_DESC)
    window: int | None = Field(default=None, description=_WINDOW_DESC)
    question: str | None = Field(default=None, description="What to find out from the picture.")


class ClickInComputerAppParams(_AimParams):
    pid: int = Field(description=_PID_DESC)
    window: int | None = Field(default=None, description=_WINDOW_DESC)
    button: MouseButton | None = Field(default=None, description=_BUTTON_DESC)
    clicks: int | None = Field(default=None, description="1 to 3.")
    step: str | None = Field(default=None, max_length=160, description=_STEP_DESC)


class DragInComputerAppParams(BaseModel):
    pid: int = Field(description=_PID_DESC)
    window: int | None = Field(default=None, description=_WINDOW_DESC)
    start_x: float = Field(description=_X_DESC)
    start_y: float = Field(description=_Y_DESC)
    end_x: float = Field(description=_X_DESC)
    end_y: float = Field(description=_Y_DESC)
    button: MouseButton | None = Field(default=None, description=_BUTTON_DESC)
    step: str | None = Field(default=None, max_length=160, description=_STEP_DESC)


class HoverInComputerAppParams(_AimParams):
    pid: int = Field(description=_PID_DESC)
    window: int | None = Field(default=None, description=_WINDOW_DESC)


class ScrollInComputerAppParams(_AimParams):
    pid: int = Field(description=_PID_DESC)
    window: int | None = Field(default=None, description=_WINDOW_DESC)
    direction: Literal["up", "down", "left", "right"] = Field(description="Which way.")
    amount: int | None = Field(default=None, description="1 to 50 steps.")


class PressKeyInComputerAppParams(BaseModel):
    pid: int = Field(description=_PID_DESC)
    key: str = Field(description="The key, such as return or cmd+f. Required.")
    step: str | None = Field(default=None, max_length=160, description=_STEP_DESC)


class TypeInComputerAppParams(_AimParams):
    pid: int = Field(description=_PID_DESC)
    text: str = Field(description="The words, up to 20,000 characters. Required.")
    step: str | None = Field(default=None, max_length=160, description=_STEP_DESC)


class SetComputerAppValueParams(BaseModel):
    pid: int = Field(description=_PID_DESC)
    element: int = Field(description=_ELEMENT_DESC)
    snapshot: str = Field(description=_SNAPSHOT_DESC)
    value: Any = Field(description="The new value.")


class PerformComputerAppActionParams(BaseModel):
    pid: int = Field(description=_PID_DESC)
    element: int = Field(description=_ELEMENT_DESC)
    snapshot: str = Field(description=_SNAPSHOT_DESC)
    action_name: str = Field(alias="action", description="One of the element's actions.")


class WaitForComputerAppParams(BaseModel):
    ms: int = Field(description="1 to 3000 milliseconds. Required.")


class FocusComputerAppParams(BaseModel):
    pid: int = Field(description=_PID_DESC)
    window: int | None = Field(default=None, description=_WINDOW_DESC)


@dataclass(frozen=True)
class _Spec:
    """One tool. Its `own` arguments are read by the tool and never sent in the ask."""

    name: str
    method: str
    description: str
    params: type[BaseModel]
    fields: dict[str, _Field]
    required: tuple[str, ...] = ()
    changes: bool = False
    aimed: bool = False
    said: Callable[[JsonObject, str], JsonObject] | None = None
    own: tuple[str, ...] = ()
    step: Words = field(kw_only=True)
    within_s: Callable[[JsonObject], float] = field(default=lambda _params: _ANSWER_S)


def _params(spec: _Spec, args: JsonObject) -> JsonObject | str:
    params: JsonObject = {}
    for name, given in spec.fields.items():
        value = args.get(name)
        if value is None:
            continue
        if isinstance(value, bool) is not (given.kind is bool) or not isinstance(value, given.kind):
            return f"{name} must be {given.words}."
        if given.choices and value not in given.choices:
            return f"{name} must be one of: {', '.join(given.choices)}."
        if name not in spec.own:
            params[name] = value
    if missing := [name for name in spec.required if name not in params]:
        return f"{' and '.join(missing)} {'is' if len(missing) == 1 else 'are'} required."
    if spec.aimed and (refusal := _aim_refusal(params)):
        return refusal
    if spec.name == "DragInComputerApp":
        params["start"] = {"x": params.pop("start_x"), "y": params.pop("start_y")}
        params["end"] = {"x": params.pop("end_x"), "y": params.pop("end_y")}
    if spec.name == "FindComputerApp" and ("name" in params) == ("bundle_id" in params):
        return "Give the app's name or its bundle_id, one of them."
    return params


def _aim_refusal(params: JsonObject) -> str | None:
    element = "element" in params or "snapshot" in params
    point = "x" in params or "y" in params
    if element == point:
        return "Aim at an element with its snapshot, or at x and y; one of them."
    if element and not ("element" in params and "snapshot" in params):
        return "An element is aimed at with its snapshot from ReadComputerAppState."
    if point and not ("x" in params and "y" in params):
        return "A point is aimed at with both x and y."
    width, height = _CANVAS
    if point and not (0 <= params["x"] < width and 0 <= params["y"] < height):
        return "x and y must fall on the 1280×800 canvas: x 0 to 1279, y 0 to 799."
    return None


def _check_named_target(context: ToolContext, params: JsonObject) -> bool:
    task = context.run_state.task
    devices = context.services.devices
    if task is None or not devices:
        return False
    identity = devices.compose_window(task.id)
    if not identity:
        return False
    pid, window, bundle, _, _ = identity
    return (params.get("pid"), params.get("window"), params.get("expected_bundle_id")) == (
        pid,
        window,
        bundle,
    )


def _before_dispatch(
    context: ToolContext, desktop: Device, name: str, params: JsonObject
) -> Callable[[], None]:
    def check() -> None:
        current = compose_control.desktop(context)
        if (
            current is not desktop
            or USERS_APPS not in desktop.connectors
            or (name in USES_AN_APP and not still_allowed(context, params["pid"]))
            or (params.get("front_only") and not _check_named_target(context, params))
        ):
            # A typed refusal ends this press without retrying on another Mac.
            raise Refused("access_revoked", "Access changed before the request was sent.")

    return check


async def _ask(spec: _Spec, params: JsonObject, context: ToolContext) -> DeviceAnswer | str:
    device_id = pinned(context)
    scroll = False
    guard = None
    if context.run.in_compose:
        desktop = compose_control.desktop(context)
        if (
            desktop is None
            or USERS_APPS not in desktop.connectors
            or (device_id is not None and device_id != desktop.device_id)
        ):
            return tool_error("This press can no longer use apps on that Mac.")
        if spec.name == "FindComputerApp" and params.get("launch"):
            return tool_error("Use an open app in Compose. Ask the user to open this one.")
        named = context.run_state.tool_call_id.startswith("named_control_")
        scroll = named and spec.name == "ScrollInComputerApp"
        if (spec.name == "ClickInComputerApp" or scroll) and not still_allowed(
            context, params["pid"]
        ):
            return tool_error("Access to this app is no longer available.")
        if named and spec.name in {
            "ReadComputerAppState",
            "ClickInComputerApp",
            "ScrollInComputerApp",
        }:
            if not _check_named_target(context, params) or (scroll and "element" not in params):
                return tool_error("The original window is no longer available.")
            params["front_only"] = True
            if spec.name == "ReadComputerAppState" and context.run_state.tool_call_id.startswith(
                "named_control_scroll_read_"
            ):
                params["check_scroll_support"] = True
            if compose_control.READ_AGAIN in context.run_state.tool_call_id:
                # The app may be about to show what the input changed. Only look again.
                if await wait_a_while(context, _SETTLES_S):
                    return tool_error("Atlas stopped waiting: the user pressed Stop.")
                if not _check_named_target(context, params):
                    return tool_error("The original window is no longer available.")
        device_id = desktop.device_id
        guard = _before_dispatch(context, desktop, spec.name, params)
    with authority.also_guarded(guard) if guard else nullcontext():
        return await ask_mac(
            context,
            USERS_APPS,
            spec.method,
            params,
            within_s=spec.within_s(params),
            device_id=device_id or used_last(context, USERS_APPS),
            changes=spec.changes or scroll,
        )


async def _front_at_press(
    spec: _Spec, params: JsonObject, context: ToolContext, reply: DeviceAnswer
) -> JsonObject | str:
    """During a Mac overlay transition there can briefly be no active regular app.

    Observe only. Never focus an app, retry input or wait past a different active app.
    Only the app from the photographed window belongs in this named press's history.
    """
    devices, task = context.services.devices, context.run_state.task
    if devices is None or task is None:
        return tool_error("The original window is no longer available.")
    identity = devices.compose_window(task.id)
    if not identity:
        return tool_error("The original window is no longer available.")
    pid, _, bundle, app, _ = identity
    device = reply.device_id
    for delay in (0.14, 0.28, 0.44, 0.0):
        apps = cast(list[JsonObject], reply.result.get("apps", []))
        matches = [item for item in apps if item.get("pid") == pid]
        if len(matches) != 1 or any(item.get("active") and item.get("pid") != pid for item in apps):
            break
        item = matches[0]
        if (
            item.get("bundle_id") != bundle
            or item.get("name") != app
            or item.get("checks_bundle_id") is not True
            or item.get("hidden") is not False
        ):
            break
        if item.get("active") is True:
            return {"apps": matches}
        if item.get("active") is not False or delay == 0:
            break
        if await wait_a_while(context, delay) or devices.compose_window(task.id) != identity:
            break
        checked = await _ask(spec, params, context)
        if isinstance(checked, str) or checked.device_id != device:
            break
        reply = checked
    return {"apps": []}


def _handler(spec: _Spec) -> Callable[[JsonObject, ToolContext], Any]:
    async def invoke(args: JsonObject, context: ToolContext) -> str:
        params = _params(spec, args)
        if isinstance(params, str):
            return tool_error(params)
        if isinstance(pid := params.get("pid"), int):
            app = app_of(pid, context)
            if app is None:
                return tool_error(FIND_IT_FIRST)
            params["expected_bundle_id"] = app[1]
        reply = await _ask(spec, params, context)
        if isinstance(reply, str):
            return reply
        result = _pruned(reply.result)
        if (
            spec.name == "ListComputerApps"
            and context.run.in_compose
            and context.run_state.tool_call_id.startswith("named_control_")
        ):
            front = await _front_at_press(spec, params, context, reply)
            if isinstance(front, str):
                return front
            result = front
        if spec.name == "LookAtComputerApp":
            return await _looked(args, result, reply, context)
        said = spec.said(result, reply.device_name) if spec.said else result
        separators = (",", ":") if spec.name == "ReadComputerAppState" else None
        return json.dumps({**on_mac(reply), **said}, ensure_ascii=False, separators=separators)

    return invoke


async def _looked(
    args: JsonObject, result: JsonObject, reply: DeviceAnswer, context: ToolContext
) -> str:
    """Only the side call's answer reaches the model, never the window's picture."""
    if context.services.look_at is None:
        return tool_error("Atlas can't look at pictures outside a run.")
    question = (
        text(args, "question") or "Describe what the window shows and where its controls are."
    )
    picture = Picture("image/jpeg", result["image"]["data"])
    try:
        description = await context.services.look_at(picture, _WINDOW_PICTURE + question)
    except LookFailed as error:
        return tool_error(str(error))
    title = result["window"].get("title")
    computer = reply.device_name
    return json.dumps(
        {
            **on_mac(reply),
            "window": result["window"],
            "scale": result["scale"],
            "description": description,
            "untrusted": FROM_OTHERS,
            "message": (
                f"Looked at {title!r} on {computer}." if title else f"Looked at it on {computer}."
            ),
        },
        ensure_ascii=False,
    )


def _pruned(value: object) -> Any:
    if isinstance(value, dict):
        fields = cast(JsonObject, value)
        return {name: _pruned(each) for name, each in fields.items() if each is not None}
    if isinstance(value, list):
        return [_pruned(each) for each in cast(list[object], value)]
    return value


def _listed(result: JsonObject, mac: str) -> JsonObject:
    return {**result, "message": f"{len(result['apps'])} apps are running on {mac}."}


def _resolved(result: JsonObject, mac: str) -> JsonObject:
    opened = "opened" if result["launched"] else "found"
    return {**result, "message": f"{result['app']['name']} {opened} on {mac}."}


def _permitted(result: JsonObject, mac: str) -> JsonObject:
    missing = [
        name
        for name, key in (
            ("Accessibility", "accessibility"),
            ("Screen Recording", "screen_recording"),
        )
        if not result[key]
    ]
    message = (
        f"{mac} lets Atlas drive and see apps."
        if not missing
        else f"{mac} doesn't allow Atlas {' or '.join(missing)} yet: the user turns it on for "
        "Atlas in System Settings, Privacy & Security."
    )
    return {**result, "message": message}


def _state(result: JsonObject, mac: str) -> JsonObject:
    title = result["window"].get("title")
    shown = f"{title!r} of {result['app']['name']}" if title else result["app"]["name"]
    more = (
        " The tree was cut short: aim at what you need by its point." if result["truncated"] else ""
    )
    return {
        **result,
        "untrusted": FROM_OTHERS,
        "message": f"Read {len(result['elements'])} elements of {shown} on {mac}.{more}",
    }


def _acted(done: str) -> Callable[[JsonObject, str], JsonObject]:
    def said(result: JsonObject, mac: str) -> JsonObject:
        how = _VIA.get(result["via"], "")
        return {**result, "message": f"{done} on {mac} {how}.{_LOOK_AGAIN}"}

    return said


def _focused(result: JsonObject, mac: str) -> JsonObject:
    title = result["window"].get("title")
    shown = f"{title!r} of {result['app']['name']}" if title else result["app"]["name"]
    return {**result, "message": f"Brought {shown} into view on {mac}."}


def _waited(result: JsonObject, mac: str) -> JsonObject:
    return {"message": f"Waited on {mac}."}


_SPECS = (
    _Spec(
        "ListComputerApps",
        "apps.list",
        "List the apps running on the user's computer that have a Dock icon (on Windows, a "
        "taskbar button), each with its pid, bundle_id, whether it is in front and whether it is "
        "hidden. Start here to find the app to drive. Not for the system's own search, "
        "notifications, menu bar extras, Start menu or tray icons: they aren't listed and can't "
        "be driven. Returns the apps and the computer they run on.",
        EmptyParams,
        {},
        said=_listed,
        step=("check", "the apps open on your Mac"),
    ),
    _Spec(
        "FindComputerApp",
        "apps.resolve",
        "Find one app on the user's computer by its name or its bundle_id, ignoring case, and its "
        "pid. With launch, open it when it is installed but not running. Don't use launch for a "
        "web browser: it comes to the front of the user's screen. Returns the app, with its "
        "pid, and whether it was opened.",
        FindComputerAppParams,
        {"name": _string(), "bundle_id": _string(), "launch": _boolean()},
        said=_resolved,
        step=("find", "an app on your Mac"),
    ),
    _Spec(
        "CheckComputerAppPermissions",
        "apps.permissions",
        "Whether the user's computer lets Atlas drive apps and see their windows: on a Mac, "
        "Accessibility and Screen Recording; Windows asks for neither. Not needed before acting: "
        "an action refused for a missing permission says which. Returns each permission, on or "
        "off.",
        EmptyParams,
        {},
        said=_permitted,
        step=("check", "what your Mac lets Atlas do"),
    ),
    _Spec(
        "ReadComputerAppState",
        "apps.state",
        "Read one window of the app as its accessibility tree: every element with its id, role, "
        "title, value, frame in canvas pixels and actions, plus the window, its scale and the "
        "app's other windows. Returns them as a new snapshot: aim actions with an element id and "
        "that snapshot, and read the state again after the app changes (an older snapshot is "
        "refused). A password field's value is never read. Not for what the window looks like "
        "(LookAtComputerApp).",
        ReadComputerAppStateParams,
        {"pid": _PID, "window": _WINDOW, "menus": _boolean()},
        ("pid",),
        said=_state,
        step=("read", "an app's window on your Mac"),
    ),
    _Spec(
        "LookAtComputerApp",
        "apps.screenshot",
        "Look at one window of the app: a picture of it on a 1280×800 canvas, drawn at its "
        "top-left, is looked at and your question answered with canvas pixel coordinates. The "
        "picture itself never enters the conversation. Not for element ids: ReadComputerAppState "
        "gives those. Returns the answer, the window and its scale.",
        LookAtComputerAppParams,
        {"pid": _PID, "window": _WINDOW, "question": _string()},
        ("pid",),
        own=("question",),
        step=("look", "at an app on your Mac"),
    ),
    _Spec(
        "ClickInComputerApp",
        "apps.click",
        "Click in the app in the background, without moving the user's cursor or bringing the "
        "app to the front: aim at an element (with its snapshot) or a canvas point. One left "
        "click presses a button or focuses a field; a right click opens its menu. The clicked "
        "field is where TypeInComputerApp writes next. Not for moving the pointer without clicking "
        "(HoverInComputerApp). Returns how the click was done, not what it changed.",
        ClickInComputerAppParams,
        {
            **_AIM,
            "pid": _PID,
            "window": _WINDOW,
            "button": _BUTTON,
            "clicks": _integer(),
            "step": _string(),
        },
        ("pid",),
        changes=True,
        aimed=True,
        own=("step",),
        said=_acted("Clicked"),
        step=("click", "in an app on your Mac"),
    ),
    _Spec(
        "DragInComputerApp",
        "apps.drag",
        "Drag in the app from one canvas point to another, all four coordinates required. A drag "
        "always waits on the user's card, so prefer ScrollInComputerApp to scroll. Returns how it "
        "was done.",
        DragInComputerAppParams,
        {
            "pid": _PID,
            "window": _WINDOW,
            "start_x": _X,
            "start_y": _Y,
            "end_x": _X,
            "end_y": _Y,
            "button": _BUTTON,
            "step": _string(),
        },
        ("pid", "start_x", "start_y", "end_x", "end_y"),
        changes=True,
        own=("step",),
        said=_acted("Dragged"),
        step=("drag", "in an app on your Mac"),
    ),
    _Spec(
        "HoverInComputerApp",
        "apps.move",
        "Move the app's pointer over an element or a canvas point, to show what hovering shows. "
        "The user's own cursor stays where it is. Not a click: it changes nothing. Returns how "
        "it was done.",
        HoverInComputerAppParams,
        {**_AIM, "pid": _PID, "window": _WINDOW},
        ("pid",),
        aimed=True,
        said=_acted("Moved the pointer"),
        step=("look", "under the pointer in an app on your Mac"),
    ),
    _Spec(
        "ScrollInComputerApp",
        "apps.scroll",
        "Scroll the area at an element or a canvas point of the app, amount steps (default 3) "
        "of a tenth of its visible size each. Prefer it to dragging a scroll bar, which waits on "
        "the user's card. Returns how it was done.",
        ScrollInComputerAppParams,
        {
            **_AIM,
            "pid": _PID,
            "window": _WINDOW,
            "direction": _string("up", "down", "left", "right"),
            "amount": _integer(),
        },
        ("pid", "direction"),
        aimed=True,
        said=_acted("Scrolled"),
        step=("scroll", "in an app on your Mac"),
    ),
    _Spec(
        "PressKeyInComputerApp",
        "apps.key",
        "Press a key in the app, with modifiers joined by +: return, tab, escape, backspace, "
        "arrows, home, end, pageup, f1 to f12 or one character, with cmd, shift, alt, ctrl or fn "
        "(cmd+shift+s). Not cmd+L, cmd+T or cmd+N in a web browser: it comes to the front. On "
        "Windows a key with ctrl or cmd (the Windows key), or shift on a key that isn't a "
        "character, is refused, as Windows can't send them to an app in the background: use the "
        "app's menu or button instead. "
        "Returns how the key was sent.",
        PressKeyInComputerAppParams,
        {"pid": _PID, "key": _string(), "step": _string()},
        ("pid", "key"),
        changes=True,
        own=("step",),
        said=_acted("Pressed the key"),
        step=("press", "a key in an app on your Mac"),
    ),
    _Spec(
        "TypeInComputerApp",
        "apps.type",
        "Type words into a field of the app: the element given (with its snapshot), else the "
        "field the last click selected, else the focused one; then they are read back. Click a "
        "field first when none is focused. Not for a password field: it is refused and the user "
        "types it. "
        "Returns how the words were typed.",
        TypeInComputerAppParams,
        {"pid": _PID, "text": _string(), "step": _string(), **_AIM},
        ("pid", "text"),
        changes=True,
        own=("step",),
        said=_acted("Typed"),
        step=("type", "in an app on your Mac"),
    ),
    _Spec(
        "SetComputerAppValue",
        "apps.set_value",
        "Replace a settable element's whole value (a field's text, a slider's number) and read "
        "it back; prefer it to typing when the element is settable. Not for an element that "
        "isn't settable: click it and type. Returns how it was set.",
        SetComputerAppValueParams,
        {
            "pid": _PID,
            "element": _ELEMENT,
            "snapshot": _SNAPSHOT,
            "value": _Field((str, int, float), "text or a number"),
        },
        ("pid", "element", "snapshot", "value"),
        changes=True,
        said=_acted("Set the value"),
        step=("fill", "in a field in an app on your Mac"),
    ),
    _Spec(
        "PerformComputerAppAction",
        "apps.action",
        "Do one of the actions an element lists in ReadComputerAppState, such as AXPress or "
        "AXShowMenu on a Mac, Invoke or Toggle on Windows. Not for an element that lists no "
        "actions: click it with ClickInComputerApp. Returns how it was done.",
        PerformComputerAppActionParams,
        {"pid": _PID, "element": _ELEMENT, "snapshot": _SNAPSHOT, "action": _string()},
        ("pid", "element", "snapshot", "action"),
        changes=True,
        said=_acted("Did the action"),
        step=("work", "in an app on your Mac"),
    ),
    _Spec(
        "FocusComputerApp",
        "apps.focus",
        "Bring a running app and its window onto the current desktop: unhide it, restore a "
        "minimized window, switch to its desktop/Space (for example when Atlas is in full-screen), "
        "or reopen its main window when none is open. Use this after LookAtComputerApp or "
        "ReadComputerAppState reports no window on the current desktop. Not for launching an app "
        "that isn't running (FindComputerApp with launch) or when a window is already reachable "
        "in the background. Returns the app and the window now in view.",
        FocusComputerAppParams,
        {"pid": _PID, "window": _WINDOW},
        ("pid",),
        said=_focused,
        step=("open", "an app on your Mac"),
    ),
    _Spec(
        "WaitForComputerApp",
        "apps.wait",
        "Wait up to three seconds for the app to finish something before acting again; not for "
        "longer waits. Returns only that it waited: look again afterwards.",
        WaitForComputerAppParams,
        {"ms": _integer()},
        ("ms",),
        said=_waited,
        within_s=lambda params: _ANSWER_S + params["ms"] / 1000,
        step=("wait", "for an app on your Mac"),
    ),
)


def _schema(spec: _Spec) -> JsonObject:
    return schema_from_model(spec.description, spec.params)


USERS_COMPUTER_INPUT = "acts in an app on the user's own computer"


def _on_the_users_computer(words: Words) -> Step:
    verb, rest = words
    return Step(
        words,
        about=lambda _: (verb, rest.replace("your Mac", f"your {files_computer.apps_word()}")),
    )


for _spec in _SPECS:
    register(
        _spec.name,
        _schema(_spec),
        _handler(_spec),
        needs=OnTheMac(USERS_APPS),
        namespace="computer",
        status=lambda _: on_your(files_computer.apps_word()),
        step=_on_the_users_computer(_spec.step),
        effects=Effects(
            acts=_spec.changes or _spec.name in {"FocusComputerApp", "ScrollInComputerApp"},
            users_computer_input=_spec.changes,
            auto_review=AsItRuns(USERS_COMPUTER_INPUT) if _spec.changes else None,
        ),
    )
