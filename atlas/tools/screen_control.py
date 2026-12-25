"""Foreground full-desktop screen-control tools (`toolsets.DRIVES_THE_USERS_SCREEN`): view the
active display (`LookAtComputerScreen`) and drive system UI (Spotlight, menu bar extras, OS
dialogs, cross-app drags, full keyboard shortcuts) over the device line once the user has enabled
Full-screen control and approved a per-task foreground lease.

Offered to a pinned Compose press and the userComputerUse Subagent when enabled. Every
action requires an active approved lease and a fresh `observation_id` from `LookAtComputerScreen`,
whose screenshot runs through the side vision call so raw pixels never enter chat history."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from pydantic import BaseModel, Field, ValidationError

from atlas import files_computer
from atlas.pictures import Picture
from atlas.store import tasks
from atlas.tools import compose_control
from atlas.tools.arguments import text
from atlas.tools.on_the_mac import ask_mac, on_mac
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
    schema_from_model,
    tool_error,
)
from atlas.tools.screen_lease import ABORTED_REFUSAL, SCREEN_CONTROL_CONNECTOR, unseen_target
from atlas.tools.services import DeviceAnswer, ScreenLeaseInfo
from atlas.tools.status_line import on_your
from atlas.tools.untrusted import FROM_OTHERS

_ANSWER_S = 35
OBSERVATION_MAX_AGE_S = 120.0
USERS_SCREEN_INPUT = "controls the user's active screen in the foreground"
_LOOK_AGAIN = " Call LookAtComputerScreen again to see what changed and get a fresh observation_id."
STALE_OBSERVATION = (
    "That observation_id is missing or stale. Call LookAtComputerScreen first to get a fresh "
    "observation_id before acting on the screen."
)
NO_ACTIVE_LEASE = (
    "No active foreground screen-control lease is held for this task. Request screen control in "
    "a user-initiated chat or a live Compose press before acting."
)
_SCREEN_PICTURE = (
    "This is the user's active full display ({width}×{height} screen coordinates, origin "
    "({x}, {y})). Dark exclusion rectangles mask Atlas's own windows and must never be clicked. "
    "When your answer points at a UI element, give its global screen coordinates as (x, y) "
    "within those display bounds. "
)


type _MouseButton = Literal["left", "right", "middle"]
type _ScrollDirection = Literal["up", "down", "left", "right"]

_OBS_DESC = (
    "The fresh observation_id returned by your most recent LookAtComputerScreen call. Required."
)
_X_DESC = "Global horizontal screen coordinate from LookAtComputerScreen."
_Y_DESC = "Global vertical screen coordinate from LookAtComputerScreen."
_STEP_DESC = (
    "Short plain-English description of what this action is for, shown in activity and approval "
    "cards (e.g. 'Play English playlist in Spotify')."
)


class _LookAtScreenParams(BaseModel):
    question: str | None = Field(
        default=None, description="What to check or locate on the screen, including coordinates."
    )


class _ClickScreenParams(BaseModel):
    observation_id: str = Field(description=_OBS_DESC)
    x: float = Field(description=_X_DESC)
    y: float = Field(description=_Y_DESC)
    button: _MouseButton | None = Field(default=None, description="Mouse button (default left).")
    clicks: int | None = Field(
        default=None,
        ge=1,
        le=3,
        description="1 for single click, 2 for double click, 3 for triple click.",
    )
    step: str | None = Field(default=None, max_length=160, description=_STEP_DESC)


class _DragScreenParams(BaseModel):
    observation_id: str = Field(description=_OBS_DESC)
    start_x: float = Field(description=_X_DESC)
    start_y: float = Field(description=_Y_DESC)
    end_x: float = Field(description=_X_DESC)
    end_y: float = Field(description=_Y_DESC)
    button: _MouseButton | None = Field(default=None, description="Mouse button (default left).")
    step: str | None = Field(default=None, max_length=160, description=_STEP_DESC)


class _MoveScreenParams(BaseModel):
    observation_id: str = Field(description=_OBS_DESC)
    x: float = Field(description=_X_DESC)
    y: float = Field(description=_Y_DESC)


class _ScrollScreenParams(BaseModel):
    observation_id: str = Field(description=_OBS_DESC)
    x: float = Field(description=_X_DESC)
    y: float = Field(description=_Y_DESC)
    direction: _ScrollDirection = Field(description="Scroll direction.")
    amount: int | None = Field(default=None, ge=1, le=50, description="1 to 50 steps (default 3).")


class _PressKeyScreenParams(BaseModel):
    observation_id: str = Field(description=_OBS_DESC)
    key: str = Field(description="The key or chord with modifiers joined by +, e.g. cmd+space.")
    step: str | None = Field(default=None, max_length=160, description=_STEP_DESC)


class _TypeScreenParams(BaseModel):
    observation_id: str = Field(description=_OBS_DESC)
    text: str = Field(min_length=1, description="The text to type, 1 to 20,000 characters.")
    step: str | None = Field(default=None, max_length=160, description=_STEP_DESC)


@dataclass(frozen=True)
class _Spec:
    name: str
    method: str
    description: str
    model: type[BaseModel]
    changes: bool = False
    needs_observation: bool = True
    own: tuple[str, ...] = ()
    said: Callable[[JsonObject, str], JsonObject] | None = None
    step: Words = field(kw_only=True)


def _params(spec: _Spec, args: JsonObject) -> JsonObject | str:
    try:
        validated = spec.model.model_validate(args)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"])
        return f"{where}: {first['msg']}" if where else str(first["msg"])
    params: JsonObject = {
        key: value
        for key, value in validated.model_dump(exclude_none=True).items()
        if key not in spec.own
    }
    if spec.name == "DragComputerScreen":
        params["start"] = {"x": params.pop("start_x"), "y": params.pop("start_y")}
        params["end"] = {"x": params.pop("end_x"), "y": params.pop("end_y")}
    return params


def _root_task_id(context: ToolContext) -> str | None:
    if context.run_state.task is None:
        return None
    return tasks.root(context.database, context.run_state.task).id


def _lease_for(context: ToolContext) -> tuple[str, ScreenLeaseInfo] | str:
    if context.services.devices is None or (root_id := _root_task_id(context)) is None:
        return tool_error(NO_ACTIVE_LEASE)
    leases = context.services.devices.screen_leases
    if reason := leases.aborted_reason(root_id):
        return tool_error(ABORTED_REFUSAL.format(reason=reason), code="user_aborted")
    lease = leases.active_for_task(root_id)
    if lease is None:
        return tool_error(NO_ACTIVE_LEASE, code="lease_expired")
    if context.run.in_compose:
        device = compose_control.desktop(context)
        if (
            device is None
            or device.device_id != lease.device_id
            or SCREEN_CONTROL_CONNECTOR not in device.connectors
        ):
            return tool_error("This press can no longer use that screen.")
    return root_id, lease


def _check_observation(
    root_id: str, lease: ScreenLeaseInfo, observation_id: str, context: ToolContext
) -> str | None:
    if context.services.devices is None:
        return tool_error(NO_ACTIVE_LEASE)
    if not observation_id:
        return tool_error(STALE_OBSERVATION, code="stale_observation")
    if context.services.devices.screen_leases.is_observation_fresh(
        root_id,
        lease.lease_id,
        observation_id,
        max_age_s=OBSERVATION_MAX_AGE_S,
        consume=context.run.in_compose,
    ):
        return None
    return tool_error(STALE_OBSERVATION, code="stale_observation")


def _refusal_code(error_json: str) -> str | None:
    try:
        parsed: object = json.loads(error_json)
    except ValueError:
        return None
    if not isinstance(parsed, dict):
        return None
    code = cast(JsonObject, parsed).get("code")
    return str(code) if code else None


def _handler(spec: _Spec) -> Callable[[JsonObject, ToolContext], Any]:
    async def invoke(args: JsonObject, context: ToolContext) -> str:
        params = _params(spec, args)
        if isinstance(params, str):
            return tool_error(params)
        checked_lease = _lease_for(context)
        if isinstance(checked_lease, str):
            return checked_lease
        root_id, lease = checked_lease
        if spec.needs_observation:
            reason = unseen_target(spec.name, args, lease)
            refusal = (
                tool_error(reason, code="unseen_target")
                if reason
                else _check_observation(root_id, lease, str(params["observation_id"]), context)
            )
            if refusal:
                return refusal
        capture = (
            lease.begin_capture(context.clock().timestamp()) if not spec.needs_observation else None
        )
        params["lease_id"] = lease.lease_id
        reply = await ask_mac(
            context,
            SCREEN_CONTROL_CONNECTOR,
            spec.method,
            params,
            within_s=_ANSWER_S,
            device_id=lease.device_id,
            changes=spec.changes,
        )
        if isinstance(reply, str):
            if _refusal_code(reply) == "user_aborted" and context.services.devices is not None:
                context.services.devices.screen_leases.mark_aborted(
                    lease.device_id, lease.lease_id, "user_aborted"
                )
            return reply
        if capture is not None:
            return await _looked(args, lease, capture, reply, context)
        said = spec.said(reply.result, reply.device_name) if spec.said else reply.result
        return json.dumps({**on_mac(reply), **said}, ensure_ascii=False)

    return invoke


async def _looked(
    args: JsonObject,
    lease: ScreenLeaseInfo,
    capture: int,
    reply: DeviceAnswer,
    context: ToolContext,
) -> str:
    """Only the side vision call's description enters chat history; raw screen pixels never do."""
    if context.services.look_at is None:
        return tool_error("Atlas can't look at pictures outside a run.")
    result = reply.result
    observation_id = str(result.get("observation_id") or "")
    if not observation_id:
        return tool_error("The computer returned no observation_id for the display screenshot.")
    bounds = result["screen_bounds"]
    raw_image = result.get("image")
    image: JsonObject = cast(JsonObject, raw_image) if isinstance(raw_image, dict) else {}
    media_type = str(image.get("media_type") or "image/jpeg")
    picture = Picture(media_type, str(image.get("data") or ""))
    question = (
        text(args, "question")
        or "Describe what is visible on the active display and where the relevant controls are."
    )
    prompt = (
        _SCREEN_PICTURE.format(
            width=f"{float(bounds.get('width', result.get('width', 0))):g}",
            height=f"{float(bounds.get('height', result.get('height', 0))):g}",
            x=f"{float(bounds.get('x', 0)):g}",
            y=f"{float(bounds.get('y', 0)):g}",
        )
        + question
    )
    try:
        description = await context.services.look_at(picture, prompt)
    except LookFailed as error:
        return tool_error(str(error))
    devices = context.services.devices
    if (
        devices is None
        or devices.screen_leases.active_for_task(lease.task_id) is not lease
        or not lease.record_observation(
            capture, observation_id, bounds, result.get("excluded_rects", [])
        )
    ):
        return tool_error(STALE_OBSERVATION, code="stale_observation")
    return json.dumps(
        {
            **on_mac(reply),
            "observation_id": observation_id,
            "screen_bounds": bounds,
            "scale": result.get("scale"),
            "description": description,
            "untrusted": FROM_OTHERS,
            "message": f"Looked at the active screen on {reply.device_name}.",
        },
        ensure_ascii=False,
    )


def _acted(verb: str) -> Callable[[JsonObject, str], JsonObject]:
    def said(result: JsonObject, computer: str) -> JsonObject:
        return {
            **result,
            "message": f"{verb} on {computer}'s screen.{_LOOK_AGAIN}",
        }

    return said


_SPECS: tuple[_Spec, ...] = (
    _Spec(
        "LookAtComputerScreen",
        "screen.screenshot",
        "Look at the user's active full display (with Atlas's own windows masked out) and answer "
        "a question about what is visible. Returns a fresh observation_id required by every "
        "foreground screen action. Raw display pixels stay in a side vision call and never enter "
        "chat history. Prefer background app-* tools whenever a single app suffices.",
        _LookAtScreenParams,
        needs_observation=False,
        own=("question",),
        step=("look", "at your screen"),
    ),
    _Spec(
        "ClickComputerScreen",
        "screen.click",
        "Click at global screen coordinates (x, y) under the active foreground screen lease. "
        "Requires a fresh observation_id from LookAtComputerScreen. Include a short plain-English "
        "step describing what you are clicking. Never clicks inside an Atlas window; sensitive or "
        "unidentified targets hold on an approval card. Returns how the click was sent. Not for "
        "driving a single app in the background (use ClickInComputerApp).",
        _ClickScreenParams,
        changes=True,
        own=("step",),
        said=_acted("Clicked"),
        step=("click", "on your screen"),
    ),
    _Spec(
        "DragComputerScreen",
        "screen.drag",
        "Drag across the active screen from (start_x, start_y) to (end_x, end_y). Requires a "
        "fresh observation_id from LookAtComputerScreen. A foreground drag always holds on an "
        "approval card first. Returns how the drag was sent. Not for dragging inside one "
        "background app (use DragInComputerApp).",
        _DragScreenParams,
        changes=True,
        own=("step",),
        said=_acted("Dragged"),
        step=("drag", "on your screen"),
    ),
    _Spec(
        "MoveComputerScreen",
        "screen.move",
        "Move the cursor to global screen coordinates (x, y) under the active foreground lease. "
        "Requires a fresh observation_id from LookAtComputerScreen. Returns how the move was sent. "
        "Not for hovering inside one background app (use MoveInComputerApp).",
        _MoveScreenParams,
        said=_acted("Moved the cursor"),
        step=("look", "under the cursor on your screen"),
    ),
    _Spec(
        "ScrollComputerScreen",
        "screen.scroll",
        "Scroll at global screen coordinates (x, y) under the active foreground lease. Requires a "
        "fresh observation_id from LookAtComputerScreen. Returns how the scroll was sent. Not for "
        "scrolling inside one background app (use ScrollInComputerApp).",
        _ScrollScreenParams,
        said=_acted("Scrolled"),
        step=("scroll", "on your screen"),
    ),
    _Spec(
        "PressKeyOnComputerScreen",
        "screen.key",
        "Press a key or keyboard shortcut (e.g. cmd+space, return, alt+tab) on the active screen "
        "under the foreground lease. Requires a fresh observation_id from LookAtComputerScreen. "
        "Refused if an Atlas window is focused or secure input is active. Returns how the key was "
        "sent. Not for pressing keys inside one background app (use PressKeyInComputerApp).",
        _PressKeyScreenParams,
        changes=True,
        own=("step",),
        said=_acted("Pressed the key"),
        step=("press", "a key on your screen"),
    ),
    _Spec(
        "TypeOnComputerScreen",
        "screen.type",
        "Type text into the focused non-Atlas target on the active screen under the foreground "
        "lease. Requires a fresh observation_id from LookAtComputerScreen. Refused if an Atlas "
        "window is focused or secure input (password field) is active. Returns how the text was "
        "sent. Not for typing into one background app (use TypeInComputerApp).",
        _TypeScreenParams,
        changes=True,
        own=("step",),
        said=_acted("Typed"),
        step=("type", "on your screen"),
    ),
)


def _schema(spec: _Spec) -> JsonObject:
    return schema_from_model(spec.description, spec.model)


def _on_the_users_computer(words: Words) -> Step:
    verb, rest = words
    return Step(words, about=lambda _: (verb, rest))


for _spec in _SPECS:
    register(
        _spec.name,
        _schema(_spec),
        _handler(_spec),
        needs=OnTheMac(SCREEN_CONTROL_CONNECTOR),
        namespace="computer",
        status=lambda _: on_your(files_computer.apps_word()),
        step=_on_the_users_computer(_spec.step),
        effects=Effects(
            acts=_spec.needs_observation,
            users_computer_input=_spec.changes,
            auto_review=AsItRuns(USERS_SCREEN_INPUT) if _spec.changes else None,
        ),
    )
