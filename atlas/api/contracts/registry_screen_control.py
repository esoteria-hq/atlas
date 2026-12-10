"""Device-line methods for foreground full-desktop screen control (`screen.*`)."""

from typing import Any

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.screen_control import (
    ScreenActedResult,
    ScreenClickParams,
    ScreenDragParams,
    ScreenHitTestParams,
    ScreenHitTestResult,
    ScreenKeyParams,
    ScreenLeaseEndedResult,
    ScreenLeaseEndParams,
    ScreenLeaseResumeParams,
    ScreenLeaseStartParams,
    ScreenLeaseStateResult,
    ScreenLeaseSuspendParams,
    ScreenMoveParams,
    ScreenScreenshotParams,
    ScreenScreenshotResult,
    ScreenScrollParams,
    ScreenTypeParams,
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
