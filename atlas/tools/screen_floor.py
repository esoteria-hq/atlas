"""Foreground screen-control floor (`DRIVES_THE_USERS_SCREEN`): hit-tests the point under a screen
click, blocks Atlas windows, keeps sensitive or unidentified targets on the floor, and prepares the
hit-test target for Auto Review and approval cards."""

from atlas.store import tasks
from atlas.tools.action_decision.decision import Refused
from atlas.tools.action_decision.floor import screen_input_clear
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.toolsets import DRIVES_THE_USERS_SCREEN, USERS_SCREEN_CONTROL

SCREEN_FLOOR_FALLBACK = (
    "This app input deletes for good, targets a send, payment, deletion or access control, or "
    "has an unknown target or effect, so it always waits on the user's card."
)


async def check_screen_floor(
    name: str, parsed: JsonObject, context: ToolContext
) -> tuple[str | None, JsonObject | None] | Refused:
    target: JsonObject | None = None
    if name == "ClickComputerScreen":
        hit = await _hit_test_screen(parsed, context)
        if isinstance(hit, Refused):
            return hit
        target = hit
    if screen_input_clear(name, parsed, target):
        return None, target
    return _reason(name, target), target


def reviewed_arguments(
    name: str, parsed: JsonObject, target: JsonObject | None
) -> JsonObject | None:
    if name not in DRIVES_THE_USERS_SCREEN or target is None:
        return None
    compact = {
        key: target[key]
        for key in ("app", "bundle_id", "ax_role", "subrole", "title", "description")
        if target.get(key)
    }
    return {**parsed, "target": compact} if compact else None


def _reason(name: str, target: JsonObject | None) -> str:
    if name == "DragComputerScreen":
        return "Dragging across your screen always waits for your approval first."
    if name == "PressKeyOnComputerScreen":
        return "This keyboard shortcut deletes for good, so it always waits for your approval."
    if name == "ClickComputerScreen":
        if target is None or not (
            str(target.get("app") or "").strip()
            or str(target.get("title") or "").strip()
            or str(target.get("description") or "").strip()
        ):
            return (
                "Atlas couldn't identify what app or control is under this screen click, so it "
                "waits for your approval."
            )
        return (
            "This control appears to send, pay, delete, or change access, so it always waits for "
            "your approval."
        )
    return SCREEN_FLOOR_FALLBACK


async def _hit_test_screen(parsed: JsonObject, context: ToolContext) -> JsonObject | Refused | None:
    x, y = parsed.get("x"), parsed.get("y")
    if (
        context.run_state.task is None
        or context.services.devices is None
        or not isinstance(x, (int, float))
        or not isinstance(y, (int, float))
    ):
        return None
    root = tasks.root(context.database, context.run_state.task)
    lease = context.services.devices.screen_leases.active_for_task(root.id)
    if lease is None:
        return None
    try:
        answer = await context.services.devices.ask(
            USERS_SCREEN_CONTROL,
            "screen.hit_test",
            {"lease_id": lease.lease_id, "x": x, "y": y},
            within_s=10,
            stopped=context.run_state.stopped,
            device_id=lease.device_id,
            changes=False,
        )
    except Exception as error:  # noqa: BLE001 - DeviceLine port stays decoupled from atlas.devices
        code = getattr(error, "code", None)
        if code not in {"atlas_window_blocked", "user_aborted", "lease_expired"}:
            return None
        if code == "user_aborted":
            context.services.devices.screen_leases.mark_aborted(
                lease.device_id, lease.lease_id, "user_aborted"
            )
        return Refused(tool_error(getattr(error, "message", str(error)), code=str(code)))
    if answer.result.get("is_atlas") is True:
        return Refused(
            tool_error(
                "That target belongs to Atlas itself: Atlas never clicks its own windows.",
                code="atlas_window_blocked",
            )
        )
    return answer.result
