"""Device-line methods for foreground full-desktop screen control (`screen.*`)."""

from typing import Any

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.screen_control import (
    ScreenLeaseEndedResult,
    ScreenLeaseEndParams,
    ScreenLeaseResumeParams,
    ScreenLeaseStartParams,
    ScreenLeaseStateResult,
    ScreenLeaseSuspendParams,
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
)
