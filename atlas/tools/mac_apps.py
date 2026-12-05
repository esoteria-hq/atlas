"""The Apps tools (`toolsets.DRIVES_THE_USERS_COMPUTER`): one app on the user's own computer
driven in the background through Atlas there (the connector Apps), each call one ask over the
device line that the desktop answers with a Helper command (`atlas/api/contracts/mac_apps.py`,
desktop/native/contract.md). Only a chat's userComputerUse Subagent is given them
(docs/adr/2026-10-30-atlas-drives-apps-on-the-users-computer-through-the-helper.md). A task's
first call goes to the computer the user used last, and every later one to the computer that
answered it, since an app's `pid` names it on that computer alone. A request's first call into
an app the user doesn't always allow waits on its app permission card first
(`mac_app_permission`).
Clicks, typing, keys, drags, set values and actions change something: Auto Review checks each
before it runs (`AsItRuns`, `USERS_COMPUTER_INPUT`), and the floor keeps destructive keys,
protected or unknown click/action/value targets and coordinate-only drags on their card
(`floor.app_input_clear`,
`mac_app_steps.aimed_element`)."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from atlas import files_computer
from atlas.devices.devices import Answered
from atlas.pictures import Picture
from atlas.tools.arguments import text
from atlas.tools.mac_app_permission import FIND_IT_FIRST, app_of
from atlas.tools.mac_app_steps import pinned
from atlas.tools.on_the_mac import ask_mac, on_mac, used_last
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    JsonObject,
    LookFailed,
    OnTheMac,
    Step,
    ToolContext,
    Words,
    register,
    tool_error,
)
from atlas.tools.status_line import on_your
from atlas.tools.toolsets import USERS_APPS
from atlas.tools.untrusted import FROM_OTHERS

# The computer has this long to answer, a little past the desktop's own longest wait on its
# Helper: a minute for a command sent before the Helper first answers, as its first start on a new
# Windows PC took up to 26 s; 5 s (12 s to open an app) once it has (desktop/src/main/helper/
# client.ts). The desktop answers every command within that, so this only ends a call when the
# desktop itself is stuck. A wait's own pause comes on top.
_ANSWER_S = 65
_CANVAS = (1280, 800)
# What the look at a window is told it sees, before the question.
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
    """An argument the model gives, passed on under its own name: of `kind`, as `words` say it."""

    kind: type[Any] | tuple[type[Any], ...]
    words: str
    schema: JsonObject


def _integer(description: str) -> _Field:
    return _Field(int, "a whole number", {"type": "integer", "description": description})


def _number(description: str) -> _Field:
    return _Field((int, float), "a number", {"type": "number", "description": description})


def _string(description: str, *choices: str) -> _Field:
    enum: JsonObject = {"enum": list(choices)} if choices else {}
    return _Field(str, "text", {"type": "string", "description": description, **enum})


def _boolean(description: str) -> _Field:
    return _Field(bool, "true or false", {"type": "boolean", "description": description})


_PID = _integer("The app's pid, from ListComputerApps or FindComputerApp. Required.")
_WINDOW = _integer("A window's id from ReadComputerAppState; default the app's focused window.")
_ELEMENT = _integer("An element's id from the app's latest ReadComputerAppState.")
_SNAPSHOT = _string("The snapshot of that ReadComputerAppState, which the element id belongs to.")
_X = _number("A canvas pixel, 0 to 1279 from the left, as the latest screenshot shows it.")
_Y = _number("A canvas pixel, 0 to 799 from the top, as the latest screenshot shows it.")
_BUTTON = _string("Default left.", "left", "right", "middle")
_AIM = {"element": _ELEMENT, "snapshot": _SNAPSHOT, "x": _X, "y": _Y}


@dataclass(frozen=True)
class _Spec:
    """One tool: the method it asks, its arguments (those `own` read by the tool, never asked),
    which it needs, whether it changes something and what its result says."""

    name: str
    method: str
    description: str
    fields: dict[str, _Field]
    required: tuple[str, ...] = ()
    changes: bool = False
    aimed: bool = False
    said: Callable[[JsonObject, str], JsonObject] | None = None
    own: tuple[str, ...] = ()
    step: Words = field(kw_only=True)
    within_s: Callable[[JsonObject], float] = field(default=lambda _params: _ANSWER_S)


def _params(spec: _Spec, args: JsonObject) -> JsonObject | str:
    """The ask's params from the model's arguments, or what is wrong with them."""
    params: JsonObject = {}
    for name, given in spec.fields.items():
        value = args.get(name)
        if value is None:
            continue
        if isinstance(value, bool) is not (given.kind is bool) or not isinstance(value, given.kind):
            return f"{name} must be {given.words}."
        if (choices := given.schema.get("enum")) and value not in choices:
            return f"{name} must be one of: {', '.join(choices)}."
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
    """Why an action's aim isn't one: an element with its snapshot, or x and y on the canvas."""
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
        reply = await ask_mac(
            context,
            USERS_APPS,
            spec.method,
            params,
            within_s=spec.within_s(params),
            device_id=pinned(context) or used_last(context, USERS_APPS),
            changes=spec.changes,
        )
        if isinstance(reply, str):
            return reply
        result = _pruned(reply.result)
        if spec.name == "LookAtComputerApp":
            return await _looked(args, result, reply, context)
        said = spec.said(result, reply.device_name) if spec.said else result
        return json.dumps({**on_mac(reply), **said}, ensure_ascii=False)

    return invoke


async def _looked(
    args: JsonObject, result: JsonObject, reply: Answered, context: ToolContext
) -> str:
    """The window's picture, looked at in a side call: only the answer reaches the model."""
    if context.look_at is None:
        return tool_error("Atlas can't look at pictures outside a run.")
    question = (
        text(args, "question") or "Describe what the window shows and where its controls are."
    )
    picture = Picture("image/jpeg", result["image"]["data"])
    try:
        description = await context.look_at(picture, _WINDOW_PICTURE + question)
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
    """`value` with every null left out, as the Helper leaves out what it doesn't know."""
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


def _waited(result: JsonObject, mac: str) -> JsonObject:
    return {"message": f"Waited on {mac}."}


_SPECS = (
    _Spec(
        "ListComputerApps",
        "apps.list",
        "List the apps running on the user's computer that have a Dock icon (on Windows, a "
        "taskbar button), each with its pid, bundle_id, whether it is in front and whether it is "
        "hidden. Start here to find the app to drive. Not for Spotlight, Notification Center or "
        "menu bar extras, or Windows's Start menu or tray icons: they aren't listed and can't be "
        "driven. Returns the apps and the computer they run on.",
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
        {
            "name": _string("The app's name, such as Notes."),
            "bundle_id": _string(
                "Its bundle id, such as com.apple.Notes; on Windows, its program's file name, "
                "such as notepad.exe."
            ),
            "launch": _boolean("Open it when it isn't running."),
        },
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
        {"pid": _PID, "window": _WINDOW, "menus": _boolean("The menu bar's items too.")},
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
        {
            "pid": _PID,
            "window": _WINDOW,
            "question": _string("What to find out from the picture."),
        },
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
        {**_AIM, "pid": _PID, "window": _WINDOW, "button": _BUTTON, "clicks": _integer("1 to 3.")},
        ("pid",),
        changes=True,
        aimed=True,
        said=_acted("Clicked"),
        step=("click", "in an app on your Mac"),
    ),
    _Spec(
        "DragInComputerApp",
        "apps.drag",
        "Drag in the app from one canvas point to another, all four coordinates required. A drag "
        "always waits on the user's card, so prefer ScrollInComputerApp to scroll. Returns how it "
        "was done.",
        {
            "pid": _PID,
            "window": _WINDOW,
            "start_x": _X,
            "start_y": _Y,
            "end_x": _X,
            "end_y": _Y,
            "button": _BUTTON,
        },
        ("pid", "start_x", "start_y", "end_x", "end_y"),
        changes=True,
        said=_acted("Dragged"),
        step=("drag", "in an app on your Mac"),
    ),
    _Spec(
        "HoverInComputerApp",
        "apps.move",
        "Move the app's pointer over an element or a canvas point, to show what hovering shows. "
        "The user's own cursor stays where it is. Not a click: it changes nothing. Returns how "
        "it was done.",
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
        {
            **_AIM,
            "pid": _PID,
            "window": _WINDOW,
            "direction": _string("Which way.", "up", "down", "left", "right"),
            "amount": _integer("1 to 50 steps."),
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
        {"pid": _PID, "key": _string("The key, such as return or cmd+f. Required.")},
        ("pid", "key"),
        changes=True,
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
        {"pid": _PID, "text": _string("The words, up to 20,000 characters. Required."), **_AIM},
        ("pid", "text"),
        changes=True,
        said=_acted("Typed"),
        step=("type", "in an app on your Mac"),
    ),
    _Spec(
        "SetComputerAppValue",
        "apps.set_value",
        "Replace a settable element's whole value (a field's text, a slider's number) and read "
        "it back; prefer it to typing when the element is settable. Not for an element that "
        "isn't settable: click it and type. Returns how it was set.",
        {
            "pid": _PID,
            "element": _ELEMENT,
            "snapshot": _SNAPSHOT,
            "value": _Field(
                (str, int, float), "text or a number", {"description": "The new value."}
            ),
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
        {
            "pid": _PID,
            "element": _ELEMENT,
            "snapshot": _SNAPSHOT,
            "action": _string("One of the element's actions."),
        },
        ("pid", "element", "snapshot", "action"),
        changes=True,
        said=_acted("Did the action"),
        step=("work", "in an app on your Mac"),
    ),
    _Spec(
        "WaitForComputerApp",
        "apps.wait",
        "Wait up to three seconds for the app to finish something before acting again; not for "
        "longer waits. Returns only that it waited: look again afterwards.",
        {"ms": _integer("1 to 3000 milliseconds. Required.")},
        ("ms",),
        said=_waited,
        within_s=lambda params: _ANSWER_S + params["ms"] / 1000,
        step=("wait", "for an app on your Mac"),
    ),
)


def _schema(spec: _Spec) -> JsonObject:
    return {
        "description": spec.description,
        "parameters": {
            "type": "object",
            "properties": {name: given.schema for name, given in spec.fields.items()},
            "required": list(spec.required),
        },
    }


# What the reviewer is told an input that changes something in an app on the user's own computer
# does.
USERS_COMPUTER_INPUT = "acts in an app on the user's own computer"


def _on_the_users_computer(words: Words) -> Step:
    """A step that names the computer whose apps Apps drives (`files_computer.apps_word`), a Mac
    unless a Windows app is the user's."""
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
        # An input that changes something in the app, which Auto Review checks as it runs.
        effects=Effects(
            users_computer_input=_spec.changes,
            auto_review=AsItRuns(USERS_COMPUTER_INPUT) if _spec.changes else None,
        ),
    )
