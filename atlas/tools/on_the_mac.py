"""The run's way to the user's Mac (`atlas.devices`), from its ToolContext: an ask's answer, or why
no Mac gave one, in words for the model."""

import asyncio

from atlas.devices.devices import ENGINE_DEVICE_ID, JsonObject, NotAnswered, Refused
from atlas.store import sessions
from atlas.tools.coding_tool_homes import refused_there
from atlas.tools.computer_away import without_the_users_computer
from atlas.tools.registry import ToolContext, tool_error
from atlas.tools.services import DeviceAnswer, DeviceLine
from atlas.tools.toolsets import USERS_APPS, USERS_SCREEN_CONTROL

PERMISSION_WAIT_S = 600
_MAY_LAND_UNSEEN = frozenset({USERS_APPS, USERS_SCREEN_CONTROL})
LOOK_AGAIN_S = 10
_PERMISSIONS: dict[str, tuple[str, str]] = {
    "apple_notes": ("automation", "Automation for Notes"),
    "imessage": ("full_disk_access", "Full Disk Access"),
    "mac_commands": ("full_disk_access", "Full Disk Access"),
    # Files opens a folder once the user has let Atlas into it: macOS's own prompt for each.
    "mac_files": ("files_and_folders", "access to its folders"),
    "apple_mail": ("automation", "Automation for Mail"),
    "mac_contacts": ("contacts", "Contacts access"),
}
NOT_GRANTED = (
    "The user's Mac has not granted Atlas {}, so this cannot run. Ask the user to grant it to"
    " Atlas in System Settings under Privacy & Security, then try again."
)


async def ask_mac(
    context: ToolContext,
    connector: str,
    method: str,
    params: JsonObject,
    *,
    within_s: float,
    device_id: str | None = None,
    changes: bool = True,
    any_switch: bool = False,
) -> DeviceAnswer | str:
    """The answer of the Mac with `connector` switched on that the user used last (only the one
    `device_id` names, when given), or a tool error saying why there is none: none reachable, it
    refused (with its code) or it didn't answer. An ask `changes` something unless the caller says
    it is a read (`changes=False`); when the Mac went quiet after it was asked, its error is
    `uncertain`: it may or may not have happened, so no other Mac is asked. A read goes on to the
    next awake one."""
    devices = context.services.devices
    if devices is None:
        return tool_error("This Atlas can't reach the user's computers.")
    if changes and connector in _MAY_LAND_UNSEEN and context.action.reviewed_card_id:
        # A card offers Try again on what failed, so it must not call this one failed. A run looks
        # at the app and carries on, as the refusal's words tell it to.
        params = {**params, "tell_unconfirmed": True}
    try:
        if context.decision.authority_guard:
            context.decision.authority_guard()
        return await devices.ask(
            connector,
            method,
            params,
            within_s=within_s,
            stopped=context.run_state.stopped,
            device_id=context.action.reviewed_device_id or device_id,
            changes=changes,
            any_switch=any_switch,
        )
    except Refused as refused:
        if pointer := refused_there(params):
            return tool_error(pointer, code=refused.code)
        if refused.code == "no_permission" and _waits_in_chat(context, connector):
            return await _until_allowed(
                context,
                devices,
                connector,
                method,
                params,
                refused,
                within_s=within_s,
                changes=changes,
            )
        return _refusal(refused, changes=changes)
    except NotAnswered as error:
        if changes and error.asked:
            return tool_error(
                f"{error} It may or may not have happened: look on the computer before trying"
                " again.",
                uncertain=True,
            )
        return tool_error(str(error), **without_the_mac(error))


def _refusal(refused: Refused, *, changes: bool) -> str:
    """What the Mac said no to. One that may have been done anyway is `uncertain`, so nothing asks
    for it again by itself or offers to."""
    if changes and refused.code == "unconfirmed":
        return tool_error(refused.message, code=refused.code, uncertain=True)
    return tool_error(refused.message, code=refused.code)


def without_the_mac(error: NotAnswered) -> dict[str, str]:
    """What a call no Mac answered tells the model besides why: while the Mac is asleep, gone or
    silent, to do the rest of the work without it."""
    return {"next": without_the_users_computer()} if error.away and not error.stopped else {}


def _waits_in_chat(context: ToolContext, connector: str) -> bool:
    return (
        connector in _PERMISSIONS
        and context.run_state.waiting is not None
        and sessions.sources(context.database, [context.session_id]).get(context.session_id)
        == "chat"
    )


async def _until_allowed(
    context: ToolContext,
    devices: DeviceLine,
    connector: str,
    method: str,
    params: JsonObject,
    refused: Refused,
    *,
    within_s: float,
    changes: bool,
) -> DeviceAnswer | str:
    permission, named = _PERMISSIONS[connector]
    shown = {
        "device_id": refused.device_id,
        "device_name": refused.device_name,
        "connector": connector,
        "permission": permission,
    }
    assert context.run_state.waiting is not None
    deadline = context.clock().timestamp() + PERMISSION_WAIT_S
    reason = f"it needs {named} for Atlas"
    with context.run_state.waiting(
        refused.device_name, reason, PERMISSION_WAIT_S, permission=shown
    ):
        while True:
            await _wait(context, LOOK_AGAIN_S)
            if context.run_state.stopped is not None and context.run_state.stopped.is_set():
                return tool_error("Atlas stopped waiting: the user pressed Stop.")
            if context.clock().timestamp() >= deadline:
                return tool_error(NOT_GRANTED.format(named), code="no_permission")
            try:
                if context.decision.authority_guard:
                    context.decision.authority_guard()
                return await devices.ask(
                    connector,
                    method,
                    params,
                    within_s=within_s,
                    stopped=context.run_state.stopped,
                    device_id=refused.device_id,
                    changes=changes,
                )
            except Refused as again:
                if again.code != "no_permission":
                    return _refusal(again, changes=changes)
            except NotAnswered as error:
                if changes and error.asked:
                    return tool_error(
                        f"{error} It may or may not have happened: look on the computer before"
                        " trying again.",
                        uncertain=True,
                    )


async def _wait(context: ToolContext, seconds: float) -> None:
    providers = context.services.providers
    waited = asyncio.ensure_future(
        providers.wait(seconds) if providers is not None else asyncio.sleep(seconds)
    )
    stopping = asyncio.ensure_future(
        context.run_state.stopped.wait() if context.run_state.stopped else asyncio.Event().wait()
    )
    try:
        await asyncio.wait({waited, stopping}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        waited.cancel()
        stopping.cancel()


async def wait_a_while(context: ToolContext, seconds: float) -> bool:
    """Wait `seconds` on the providers' clock (a test's moves at once), cut short by Stop:
    whether the user pressed Stop."""
    await _wait(context, seconds)
    return context.run_state.stopped is not None and context.run_state.stopped.is_set()


def on_mac(answered: DeviceAnswer) -> dict[str, str]:
    """The computer an answer came from, as every tool's result on it names it: `computer`, never
    `mac`, since a Windows PC and the engine's own Device answer too, and its `machineId`
    (ListMachines's), which the next call passes to stay on it."""
    return {"computer": answered.device_name, "machineId": answered.device_id}


def used_last(context: ToolContext, connector: str) -> str | None:
    """The Mac with `connector` switched on that the user used last: a change goes to it alone,
    never on to another when it goes quiet."""
    devices = context.services.devices
    if devices is None:
        return None
    on = [d for d in devices.switched_on(connector) if d.device_id != ENGINE_DEVICE_ID]
    return on[0].device_id if on else None
