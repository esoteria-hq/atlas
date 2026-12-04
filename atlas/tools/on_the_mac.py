"""The run's way to the rep's Mac (`atlas.devices`), from its ToolContext: an ask's answer, or why
no Mac gave one, in words for the model. In a chat, an ask macOS keeps Atlas out of waits for the
user to let it in: the step says "Waiting for
permission on <Mac>" (the card's Open settings), the Mac is asked again now and then, and the
call carries on once allowed, or says the Mac "has not granted" it."""

import asyncio

from atlas.devices.devices import (
    ENGINE_DEVICE_ID,
    Answered,
    Devices,
    JsonObject,
    NotAnswered,
    Refused,
)
from atlas.integrations.providers import Providers
from atlas.store import sessions
from atlas.tools.coding_tool_homes import refused_there
from atlas.tools.computer_away import without_the_users_computer
from atlas.tools.registry import ToolContext, tool_error

# How long a chat's Mac tool waits for the user to let Atlas in, and how often it asks again.
PERMISSION_WAIT_S = 600
LOOK_AGAIN_S = 10
# What macOS keeps Atlas out of each Mac app without: the permission, and its name for the model.
_PERMISSIONS: dict[str, tuple[str, str]] = {
    "apple_notes": ("automation", "Automation for Notes"),
    "imessage": ("full_disk_access", "Full Disk Access"),
    "mac_commands": ("full_disk_access", "Full Disk Access"),
    # Files opens a folder once the user has let Atlas into it: macOS's own prompt for each.
    "mac_files": ("files_and_folders", "access to its folders"),
    "apple_mail": ("automation", "Automation for Mail"),
    "mac_contacts": ("contacts", "Contacts access"),
}
# The words once the wait ends with the permission still missing.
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
) -> Answered | str:
    """The answer of the Mac with `connector` switched on that the user used last (only the one
    `device_id` names, when given), or a tool error saying why there is none: none reachable, it
    refused (with its code) or it didn't answer. An ask `changes` something unless the caller
    says it is a read (`changes=False`); when the Mac went quiet after it was asked, its error is
    `uncertain`: it may or may not have happened, so no other Mac is asked. A read goes on to the
    next awake one."""
    devices = context.devices
    if not isinstance(devices, Devices):
        return tool_error("This Atlas can't reach the user's computers.")
    try:
        if context.authority_guard:
            context.authority_guard()
        return await devices.ask(
            connector,
            method,
            params,
            within_s=within_s,
            stopped=context.stopped,
            device_id=context.reviewed_device_id or device_id,
            changes=changes,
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
        return tool_error(refused.message, code=refused.code)
    except NotAnswered as error:
        if changes and error.asked:
            return tool_error(
                f"{error} It may or may not have happened: look on the computer before trying"
                " again.",
                uncertain=True,
            )
        return tool_error(str(error), **without_the_mac(error))


def without_the_mac(error: NotAnswered) -> dict[str, str]:
    """What a call no Mac answered tells the model besides why: while the Mac is asleep, gone or
    silent, to do the rest of the work without it."""
    return {"next": without_the_users_computer()} if error.away and not error.stopped else {}


def _waits_in_chat(context: ToolContext, connector: str) -> bool:
    """Whether a refusal for a permission waits for the user: a chat's step, which shows it, on
    an app whose permission Atlas can name."""
    return (
        connector in _PERMISSIONS
        and context.waiting is not None
        and sessions.sources(context.database, [context.session_id]).get(context.session_id)
        == "chat"
    )


async def _until_allowed(
    context: ToolContext,
    devices: Devices,
    connector: str,
    method: str,
    params: JsonObject,
    refused: Refused,
    *,
    within_s: float,
    changes: bool,
) -> Answered | str:
    """Ask the Mac that `refused` the ask again every LOOK_AGAIN_S seconds while its step waits
    for the user to allow Atlas in, for PERMISSION_WAIT_S at most: its answer once allowed, or why
    not. A Mac away meanwhile (Atlas reopening, so Full Disk Access takes hold) is waited for."""
    permission, named = _PERMISSIONS[connector]
    shown = {
        "device_id": refused.device_id,
        "device_name": refused.device_name,
        "connector": connector,
        "permission": permission,
    }
    assert context.waiting is not None
    deadline = context.clock().timestamp() + PERMISSION_WAIT_S
    reason = f"it needs {named} for Atlas"
    with context.waiting(refused.device_name, reason, PERMISSION_WAIT_S, permission=shown):
        while True:
            await _wait(context, LOOK_AGAIN_S)
            if context.stopped is not None and context.stopped.is_set():
                return tool_error("Atlas stopped waiting: the user pressed Stop.")
            if context.clock().timestamp() >= deadline:
                return tool_error(NOT_GRANTED.format(named), code="no_permission")
            try:
                if context.authority_guard:
                    context.authority_guard()
                return await devices.ask(
                    connector,
                    method,
                    params,
                    within_s=within_s,
                    stopped=context.stopped,
                    device_id=refused.device_id,
                    changes=changes,
                )
            except Refused as again:
                if again.code != "no_permission":
                    return tool_error(again.message, code=again.code)
            except NotAnswered as error:
                if changes and error.asked:
                    return tool_error(
                        f"{error} It may or may not have happened: look on the computer before"
                        " trying again.",
                        uncertain=True,
                    )


async def _wait(context: ToolContext, seconds: float) -> None:
    """`seconds` on the providers' clock (a test's moves at once), cut short by Stop."""
    providers = context.providers
    waited = asyncio.ensure_future(
        providers.wait(seconds) if isinstance(providers, Providers) else asyncio.sleep(seconds)
    )
    stopping = asyncio.ensure_future(
        context.stopped.wait() if context.stopped else asyncio.Event().wait()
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
    return context.stopped is not None and context.stopped.is_set()


def on_mac(answered: Answered) -> dict[str, str]:
    """The Mac an answer came from, as every Mac tool's result names it: `mac` and its
    `machineId` (ListMachines's), which the next call passes to stay on it; the engine's own
    Device, which is no Mac, as `computer`."""
    key = "computer" if answered.device_id == ENGINE_DEVICE_ID else "mac"
    return {key: answered.device_name, "machineId": answered.device_id}


def used_last(context: ToolContext, connector: str) -> str | None:
    """The Mac with `connector` switched on that the rep used last: a change goes to it alone,
    never on to another when it goes quiet."""
    devices = context.devices
    if not isinstance(devices, Devices):
        return None
    # The engine's own Device reads files but opens and changes none: those go to a Mac.
    on = [d for d in devices.switched_on(connector) if d.device_id != ENGINE_DEVICE_ID]
    return on[0].device_id if on else None
