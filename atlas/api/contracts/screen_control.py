"""Foreground full-desktop control over the device line (WS /device): session leases, suspension
while approval cards wait, and instant physical abort."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from atlas.api.contracts.registry_types import MethodContract

# The default and longest duration of one foreground screen-control lease, in seconds.
DEFAULT_SCREEN_LEASE_TTL_S = 600
MAX_SCREEN_LEASE_TTL_S = 3600

type ScreenAbortReason = Literal[
    "hotkey",
    "physical_input",
    "stop_button",
    "expired",
    "disconnect",
    "switched_off",
]
type ScreenMediaType = Literal["image/jpeg", "image/png"]
type ScreenButton = Literal["left", "right", "middle"]
type ScreenScrollDirection = Literal["up", "down", "left", "right"]
type ScreenActVia = Literal["events", "ax"]


class ScreenLeaseStartParams(BaseModel):
    """Start a time-bounded foreground screen-control lease on this computer for one chat task."""

    model_config = ConfigDict(extra="forbid")

    lease_id: Annotated[str, Field(min_length=1)]
    task_id: Annotated[str, Field(min_length=1)]
    ttl_seconds: Annotated[int, Field(ge=1, le=MAX_SCREEN_LEASE_TTL_S)] = DEFAULT_SCREEN_LEASE_TTL_S
    summary: str | None = None


class ScreenLeaseStateResult(BaseModel):
    """How the foreground screen-control lease stands on this computer."""

    model_config = ConfigDict(extra="forbid")

    lease_id: str
    active: bool
    suspended: bool = False
    expires_at: float | None = Field(
        default=None, description="When the lease expires automatically, Unix seconds."
    )


class ScreenLeaseSuspendParams(BaseModel):
    """Pause the active foreground screen-control lease while an approval card waits on the user."""

    model_config = ConfigDict(extra="forbid")

    lease_id: Annotated[str, Field(min_length=1)]
    reason: str | None = None


class ScreenLeaseResumeParams(BaseModel):
    """Resume a paused foreground screen-control lease once its approval card settles."""

    model_config = ConfigDict(extra="forbid")

    lease_id: Annotated[str, Field(min_length=1)]


class ScreenLeaseEndParams(BaseModel):
    """End the foreground screen-control lease cleanly once its task finishes or stops."""

    model_config = ConfigDict(extra="forbid")

    lease_id: Annotated[str, Field(min_length=1)]
    reason: str | None = None


class ScreenLeaseEndedResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lease_id: str
    ended: bool


class ScreenControlLease(BaseModel):
    """A foreground screen-control session grant card (`screen_control.lease`): "Let Atlas
    control your screen for this task?"."""

    model_config = ConfigDict(extra="forbid")

    shortcut: str = Field(
        min_length=1,
        description="The global shortcut that aborts foreground screen control immediately.",
    )
    device_name: str = Field(
        min_length=1,
        description="The computer whose screen Atlas asks to control.",
    )


class DeviceScreenAborted(BaseModel):
    """The user or computer ended the active foreground screen-control lease immediately."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["screen.aborted"]
    lease_id: str
    reason: ScreenAbortReason


class ScreenRect(BaseModel):
    """A rectangle on the user's display in screen coordinates."""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float
    width: Annotated[float, Field(ge=0)]
    height: Annotated[float, Field(ge=0)]


class ScreenPoint(BaseModel):
    """One coordinate on the user's display in screen coordinates."""

    model_config = ConfigDict(extra="forbid")

    x: float
    y: float


class ScreenImage(BaseModel):
    """A captured display picture, base64-encoded."""

    model_config = ConfigDict(extra="forbid")

    media_type: ScreenMediaType
    data: str


class ScreenScreenshotParams(BaseModel):
    """Capture the active full display under an active foreground screen-control lease."""

    model_config = ConfigDict(extra="forbid")

    lease_id: Annotated[str, Field(min_length=1)]
    atlas_rects: list[ScreenRect] = Field(
        default_factory=list[ScreenRect],
        description=(
            "Optional extra Atlas window exclusion rects; the desktop also reads live windows."
        ),
    )


class ScreenScreenshotResult(BaseModel):
    """A full-display capture with its fresh observation id and Atlas exclusion metadata."""

    model_config = ConfigDict(extra="forbid")

    observation_id: Annotated[str, Field(min_length=1)]
    image: ScreenImage
    width: Annotated[int, Field(ge=1)]
    height: Annotated[int, Field(ge=1)]
    screen_bounds: ScreenRect
    scale: Annotated[float, Field(gt=0)]
    excluded_rects: list[ScreenRect] = Field(default_factory=list[ScreenRect])


class ScreenClickParams(BaseModel):
    """Click a global screen coordinate under an active foreground screen-control lease."""

    model_config = ConfigDict(extra="forbid")

    tell_unconfirmed: bool | None = Field(
        default=None,
        description="Answer `unconfirmed`, not `failed`, when it may have been done anyway.",
    )
    lease_id: Annotated[str, Field(min_length=1)]
    observation_id: Annotated[str, Field(min_length=1)]
    x: float
    y: float
    button: ScreenButton = "left"
    clicks: Annotated[int, Field(ge=1, le=3)] = 1


class ScreenDragParams(BaseModel):
    """Drag between two global screen coordinates under an active foreground lease."""

    model_config = ConfigDict(extra="forbid")

    tell_unconfirmed: bool | None = Field(
        default=None,
        description="Answer `unconfirmed`, not `failed`, when it may have been done anyway.",
    )
    lease_id: Annotated[str, Field(min_length=1)]
    observation_id: Annotated[str, Field(min_length=1)]
    start: ScreenPoint
    end: ScreenPoint
    button: ScreenButton = "left"


class ScreenMoveParams(BaseModel):
    """Move the cursor to a global screen coordinate under an active foreground lease."""

    model_config = ConfigDict(extra="forbid")

    lease_id: Annotated[str, Field(min_length=1)]
    observation_id: Annotated[str, Field(min_length=1)]
    x: float
    y: float


class ScreenScrollParams(BaseModel):
    """Scroll at a global screen coordinate under an active foreground lease."""

    model_config = ConfigDict(extra="forbid")

    lease_id: Annotated[str, Field(min_length=1)]
    observation_id: Annotated[str, Field(min_length=1)]
    x: float
    y: float
    direction: ScreenScrollDirection
    amount: Annotated[int, Field(ge=1, le=50)] = 3


class ScreenKeyParams(BaseModel):
    """Press a key or keyboard shortcut under an active foreground lease."""

    model_config = ConfigDict(extra="forbid")

    tell_unconfirmed: bool | None = Field(
        default=None,
        description="Answer `unconfirmed`, not `failed`, when it may have been done anyway.",
    )
    lease_id: Annotated[str, Field(min_length=1)]
    observation_id: Annotated[str, Field(min_length=1)]
    key: Annotated[str, Field(min_length=1)]


class ScreenTypeParams(BaseModel):
    """Type text into the focused non-Atlas target under an active foreground lease."""

    model_config = ConfigDict(extra="forbid")

    tell_unconfirmed: bool | None = Field(
        default=None,
        description="Answer `unconfirmed`, not `failed`, when it may have been done anyway.",
    )
    lease_id: Annotated[str, Field(min_length=1)]
    observation_id: Annotated[str, Field(min_length=1)]
    text: Annotated[str, Field(min_length=1, max_length=20_000)]


class ScreenActedResult(BaseModel):
    """How a foreground screen action was delivered."""

    model_config = ConfigDict(extra="forbid")

    via: ScreenActVia = "events"


class ScreenHitTestParams(BaseModel):
    """Inspect the UI element and app at a global screen coordinate before acting."""

    model_config = ConfigDict(extra="forbid")

    lease_id: Annotated[str, Field(min_length=1)]
    x: float
    y: float


class ScreenHitTestResult(BaseModel):
    """The target found at a global screen coordinate for Action Floor inspection."""

    model_config = ConfigDict(extra="forbid")

    is_atlas: bool = False
    app: str = ""
    title: str = ""
    description: str = ""
    ax_role: str = ""
    pid: int | None = None
    bundle_id: str | None = None
    subrole: str | None = None
    window_bounds: ScreenRect | None = None


type ScreenDeviceParams = (
    ScreenLeaseStartParams
    | ScreenLeaseSuspendParams
    | ScreenLeaseResumeParams
    | ScreenLeaseEndParams
    | ScreenScreenshotParams
    | ScreenClickParams
    | ScreenDragParams
    | ScreenMoveParams
    | ScreenScrollParams
    | ScreenKeyParams
    | ScreenTypeParams
    | ScreenHitTestParams
)

type ScreenDeviceResult = (
    ScreenLeaseStateResult
    | ScreenLeaseEndedResult
    | ScreenScreenshotResult
    | ScreenActedResult
    | ScreenHitTestResult
)


SCREEN_DEVICE_METHODS: tuple[MethodContract[Any, Any], ...] = (
    MethodContract(
        "screen.lease_start",
        ScreenLeaseStartParams,
        ScreenLeaseStateResult,
        "Start an approved foreground screen-control lease on this computer.",
    ),
    MethodContract(
        "screen.lease_suspend",
        ScreenLeaseSuspendParams,
        ScreenLeaseStateResult,
        "Pause the active foreground screen-control lease while an approval card waits.",
    ),
    MethodContract(
        "screen.lease_resume",
        ScreenLeaseResumeParams,
        ScreenLeaseStateResult,
        "Resume a paused foreground screen-control lease once its approval card settles.",
    ),
    MethodContract(
        "screen.lease_end",
        ScreenLeaseEndParams,
        ScreenLeaseEndedResult,
        "End the foreground screen-control lease cleanly once its task finishes or stops.",
    ),
    MethodContract(
        "screen.screenshot",
        ScreenScreenshotParams,
        ScreenScreenshotResult,
        "Capture the active full display under an approved foreground lease, masking Atlas.",
    ),
    MethodContract(
        "screen.click",
        ScreenClickParams,
        ScreenActedResult,
        "Click a global screen coordinate under an approved foreground lease.",
    ),
    MethodContract(
        "screen.drag",
        ScreenDragParams,
        ScreenActedResult,
        "Drag between two global screen coordinates under an approved foreground lease.",
    ),
    MethodContract(
        "screen.move",
        ScreenMoveParams,
        ScreenActedResult,
        "Move the cursor to a global screen coordinate under an approved foreground lease.",
    ),
    MethodContract(
        "screen.scroll",
        ScreenScrollParams,
        ScreenActedResult,
        "Scroll at a global screen coordinate under an approved foreground lease.",
    ),
    MethodContract(
        "screen.key",
        ScreenKeyParams,
        ScreenActedResult,
        "Press a key or keyboard shortcut under an approved foreground lease.",
    ),
    MethodContract(
        "screen.type",
        ScreenTypeParams,
        ScreenActedResult,
        "Type text into the focused non-Atlas target under an approved foreground lease.",
    ),
    MethodContract(
        "screen.hit_test",
        ScreenHitTestParams,
        ScreenHitTestResult,
        "Inspect the UI element and app at a global screen coordinate for Action Floor review.",
    ),
)
