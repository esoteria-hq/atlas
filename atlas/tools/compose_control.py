"""The desktop a spoken press may use. Its own device switches narrow the session's tools."""

from atlas.tools.services import Device
from atlas.tools.tool_context import ToolContext
from atlas.tools.toolsets import (
    DRIVES_THE_USERS_COMPUTER,
    DRIVES_THE_USERS_SCREEN,
    USERS_APPS,
    USERS_SCREEN_CONTROL,
)

# In a named press's call id: look once more after a moment, as the app may still be about to show
# what the last input changed.
READ_AGAIN = "again_"


def desktop(context: ToolContext, *, app: str = "") -> Device | None:
    """Only the live desktop the user pressed on. A resumed task keeps its original pin."""
    task, devices = context.run_state.task, context.services.devices
    run = context.run
    if (
        not devices
        or not task
        or not run.in_compose
        or not run.users_words
        or run.subagent
        or run.session != "compose"
        or run.toolset != "compose"
        or task.stop_requested
        or task.superseded
        or (context.run_state.stopped and context.run_state.stopped.is_set())
    ):
        return None
    device = devices.compose_device(task.id, app=app)
    reviewed = context.action.reviewed_device_id
    if device is None or (reviewed and device.device_id != reviewed):
        return None
    return device


def withheld(context: ToolContext) -> frozenset[str]:
    if not context.run.in_compose:
        return frozenset()
    device = desktop(context)
    if device is None:
        return DRIVES_THE_USERS_COMPUTER
    hidden = frozenset[str]()
    if USERS_APPS not in device.connectors:
        hidden |= DRIVES_THE_USERS_COMPUTER - DRIVES_THE_USERS_SCREEN
    if USERS_SCREEN_CONTROL not in device.connectors:
        hidden |= DRIVES_THE_USERS_SCREEN
    return hidden
