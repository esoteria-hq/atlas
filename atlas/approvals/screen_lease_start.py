"""Carry out an approved `screen_control.lease` card by starting the lease on the device."""

import asyncio
import contextlib
import uuid

from atlas.approvals.card_endings import finish
from atlas.connections.reach import Using
from atlas.devices.devices import Devices, NotAnswered
from atlas.devices.devices import Refused as DeviceRefused
from atlas.devices.screen_leases import LeaseConflict, StartScreenLease
from atlas.store import action_reviews, tasks
from atlas.store.approvals import Card, heard

_SCREEN_CONTROL_CONNECTOR = "mac_screen_control"
_LEASE_TTL_SECONDS = 600
_LEASE_ASK_WITHIN_S = 15.0
_GIVE_BACK_WITHIN_S = 5.0
_WHILE_RUNNING = 0.1
_ALLOWED = (
    "The user allowed Atlas to control their screen on {device_name} for this task. Press "
    "{shortcut} or move the mouse to stop immediately. Make the exact same {tool} call again now."
)


def _still_wanted(
    card: Card, using: Using, devices: Devices, root_id: str, device_id: str | None
) -> bool:
    """Whether the request that asked is still going, on the Mac a press was made on."""
    task = action_reviews.task_for(using.database, card.id)
    if task is None:
        return True
    root = tasks.root(using.database, task)
    if any(each.stop_requested or each.superseded for each in (task, root)):
        return False
    pressed = devices.compose_device(root_id)
    return task.trigger != "compose" or bool(pressed and pressed.device_id == device_id)


async def _give_back(devices: Devices, lease_id: str, device_id: str | None) -> None:
    """The computer may have started what nobody will use, and shows it until it is ended."""
    with contextlib.suppress(DeviceRefused, NotAnswered):
        await devices.ask(
            _SCREEN_CONTROL_CONNECTOR,
            "screen.lease_end",
            {"lease_id": lease_id, "reason": "press_ended"},
            within_s=_GIVE_BACK_WITHIN_S,
            device_id=device_id,
            any_switch=True,
        )


async def start(card: Card, using: Using, devices: Devices) -> Card:
    """Start the foreground screen-control lease on the device for `card`'s task."""
    database = using.database
    task = action_reviews.task_for(database, card.id)
    while task is not None and task.status == "running":
        await asyncio.sleep(_WHILE_RUNNING)  # noqa: TID251 - polls a state that nothing signals
        task = action_reviews.task_for(database, card.id)
    root_id = str(card.payload.get("task_id") or (tasks.root(database, task).id if task else ""))
    device_id = str(card.payload.get("device_id") or card.connection_id or "") or None
    device_name = str(card.payload.get("device_name") or card.account)
    platform = str(card.payload.get("platform") or "macos")
    shortcut = str(
        card.payload.get("shortcut")
        or ("Cmd+Shift+Escape" if platform == "macos" else "Ctrl+Shift+Escape")
    )
    if not _still_wanted(card, using, devices, root_id, device_id):
        return finish(card, using, "failed", problem="This press ended. Ask Atlas again.")
    lease_id = uuid.uuid4().hex
    try:
        answered = await devices.ask(
            _SCREEN_CONTROL_CONNECTOR,
            "screen.lease_start",
            {
                "lease_id": lease_id,
                "task_id": root_id,
                "ttl_seconds": _LEASE_TTL_SECONDS,
                "summary": card.summary,
            },
            within_s=_LEASE_ASK_WITHIN_S,
            device_id=device_id,
            stopped=using.stopped,
        )
        if (
            answered.result.get("lease_id") != lease_id
            or not answered.result.get("active")
            or answered.result.get("suspended")
        ):
            await _give_back(devices, lease_id, device_id)
            return finish(
                card, using, "failed", problem="This computer didn't start screen control."
            )
        if not _still_wanted(card, using, devices, root_id, device_id):
            await _give_back(devices, lease_id, device_id)
            return finish(card, using, "failed", problem="This press ended. Ask Atlas again.")
        devices.screen_leases.start(
            StartScreenLease(
                lease_id=lease_id,
                task_id=root_id,
                device_id=answered.device_id,
                device_name=answered.device_name,
                platform=platform,
                ttl_seconds=_LEASE_TTL_SECONDS,
            )
        )
    except (DeviceRefused, NotAnswered, LeaseConflict) as error:
        if not isinstance(error, DeviceRefused):
            await _give_back(devices, lease_id, device_id)
        return finish(card, using, "failed", problem=str(error))
    said = _ALLOWED.format(
        device_name=answered.device_name or device_name,
        shortcut=shortcut,
        tool=card.payload.get("tool", "screen control"),
    )
    done = finish(card, using, "sent", outcome={"said": said, "lease_id": lease_id})
    if task is not None and task.parent_id is not None:
        heard(database, card.id, now=using.clock().timestamp())
    return done
