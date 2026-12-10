"""Foreground full-desktop control over the device line (WS /device): session leases, suspension
while approval cards wait, and instant physical abort."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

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
