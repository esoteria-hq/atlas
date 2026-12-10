"""Which computer a command that changes it goes to, and whether Auto Review checks it there: what
the card and the gate need of `RunComputerCommand`, kept apart so the gate reaches no integration
(docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md)."""

from collections.abc import Collection

from atlas.store import mac_execution
from atlas.tools.arguments import text
from atlas.tools.registry import JsonObject, ToolContext

RUN_COMPUTER_COMMAND = "RunComputerCommand"
COMMANDS = "mac_commands"


def chosen_computer(
    args: JsonObject, context: ToolContext, *, preferring: Collection[str] = ()
) -> str | None:
    """The computer a command goes to: the one its card was decided for, the one it names, or the
    one with Commands on that the user used last, one on a platform it is `preferring` (a coding
    job's) first."""
    named = context.action.reviewed_device_id or text(args, "device_id")
    if named:
        return named
    devices = context.services.devices
    on = devices.switched_on(COMMANDS) if devices is not None else ()
    first = next((d for d in on if d.platform in preferring), on[0] if on else None)
    return first.device_id if first else None


def through_auto_review(args: JsonObject, context: ToolContext) -> bool:
    """Whether Auto Review checks the command as it runs: only where it is Always allow, since
    Ask every time puts the exact command before the user instead."""
    device = chosen_computer(args, context)
    return device is not None and mac_execution.mode(context.database, device) == "always"
