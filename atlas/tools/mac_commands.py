"""`Shell` with a Mac's `machineId`: one read-only command on the user's Mac, run at the moment
Atlas asks (`atlas.devices`) inside a sealed box the Mac sets up, which lets it read but never
change the Mac (docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md). The
box, not this tool, is what keeps it read-only. It asks first all the same, an "Allow this
on your computer?" card, raised once a Mac has commands switched on (else it says why it can't
run), which expires after 10 minutes in a chat (`api/chat_approvals.py`)."""

import json
import math

from atlas.devices.devices import Devices
from atlas.tools.arguments import text
from atlas.tools.on_the_mac import ask_mac, on_mac
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.saved import kept
from atlas.tools.untrusted import FROM_OTHERS

CONNECTOR = "mac_commands"
# The most the Mac lets a command run (`atlas/api/contracts/mac_commands.py`).
MOST_SECONDS = 120
# How much of what a command printed goes to the model; more is saved whole (the Shell's size).
_OUTPUT_CHARS = 12_000
# The Mac has this long beyond the command's own time limit to set up the box and answer.
_ANSWER_S = 15
# Only a Mac has the read-only box; Windows runs commands through RunComputerCommand alone.
_ONLY_A_MAC = (
    "Shell’s sealed command box runs only on a Mac, and none with Commands on is on the line. On"
    " Windows,"
    " run the command with RunComputerCommand instead."
)
_NOT_A_MAC = "Shell's machineId runs a command only on a Mac, and {name} isn't one."

# What a command on the Mac can and can't do, for Shell's description.
ON_THE_MAC = (
    "On the user's Mac a command runs with zsh to read what no other tool reaches: another"
    " app's own data, settings, logs, folders Spotlight skips. It runs in a sealed box: it can"
    " read anything on the Mac except where passwords and sign-ins are kept, but it can't write,"
    " delete or rename anything outside its own scratch folder (its working folder and $TMPDIR,"
    " emptied after each command), has no network, can't control or open other apps and can't"
    " change settings, so it only ever looks; a command that changes the Mac or reaches the"
    " network runs with RunComputerCommand. It never goes to the background: block_until_ms is its"
    " time limit,"
    f" at most {MOST_SECONDS * 1000} there. Ordinary tools work: ls, find, grep, cat, sqlite3,"
    " plutil, mdfind, python3; an app's settings are read from its .plist with plutil -p"
    " (defaults can't reach them in the box). A live app database is read by copying it with"
    " its -wal and -shm files into the scratch folder in the same command, then querying the"
    " copy (an app holds the original open, and the newest rows sit in its -wal). Where some"
    " apps keep their data: WhatsApp's chats are"
    " ~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared/ChatStorage.sqlite (tables"
    " ZWACHATSESSION: ZPARTNERNAME, ZLASTMESSAGEDATE; ZWAMESSAGE: ZCHATSESSION, ZTEXT,"
    " ZISFROMME, ZMESSAGEDATE; ZWAMEDIAITEM: ZMESSAGE, ZMEDIAURL, ZTITLE; dates are seconds"
    " since 2001, so add 978307200 for Unix time). App layouts change with updates: look at"
    " .tables and .schema when a query fails. Reading another app's data needs Full Disk Access"
    " for Atlas on that Mac. Filter in the command so it prints what you need."
)


async def run_on_mac(command: str, block_ms: int, args: JsonObject, context: ToolContext) -> str:
    """Run `command` on the Mac `args` names by `machineId`, stopped after `block_ms` (at most
    `MOST_SECONDS`): its exit code and what it printed, or why it couldn't run."""
    if block_ms == 0:
        return tool_error(
            "A command on the user's Mac never runs in the background: give block_until_ms, up"
            f" to {MOST_SECONDS * 1000}, as its time limit."
        )
    seconds = min(max(math.ceil(block_ms / 1000), 1), MOST_SECONDS)
    devices = context.devices
    device_id = text(args, "machineId")
    named = context.reviewed_device_id or device_id
    called = devices.called(named, CONNECTOR) if isinstance(devices, Devices) and named else None
    if called is not None and called.platform != "macos":
        if called.platform == "windows":
            return tool_error(_ONLY_A_MAC)
        return tool_error(_NOT_A_MAC.format(name=called.name))
    if isinstance(devices, Devices) and devices.switched_on(CONNECTOR):
        macs = [d.device_id for d in devices.switched_on(CONNECTOR) if d.platform == "macos"]
        if not macs or (named is not None and named not in macs):
            return tool_error(_ONLY_A_MAC)
        # The Mac used last, named in its card so Allow once runs it there.
        device_id = named or macs[0]
        args = {**args, "machineId": device_id}
        if context.reviewed_card_id is None and context.prepare_review is not None:
            # "Allow this on your computer?": the user's Allow runs it.
            return await context.prepare_review("Shell", args, context)
    answered = await ask_mac(
        context,
        CONNECTOR,
        "commands.run",
        {"command": command, "seconds": seconds},
        within_s=seconds + _ANSWER_S,
        device_id=device_id,
        changes=False,
    )
    if isinstance(answered, str):
        return answered
    ran = answered.result
    output: str = ran["output"]
    result: JsonObject = {**on_mac(answered), "exit_code": ran["exit_code"], "output": output}
    notes: list[str] = []
    if ran["cut"]:
        notes.append(
            "The Mac sent only the start and end of what it printed, the middle left out; ask for"
            " less (filter, count or limit in the command) to see the rest."
        )
    if len(output) > _OUTPUT_CHARS:
        shown = kept(context, f"mac command {command}", output, _OUTPUT_CHARS)
        result |= {"output": shown.text, **shown.saved}
        if note := shown.saved.get("note"):
            notes.append(note)
    if notes:
        result["note"] = " ".join(notes)
    named = command if len(command) <= 80 else command[:79] + "…"
    if ran["timed_out"]:
        happened = f": stopped after {seconds} s, its time limit"
    else:
        happened = f" (exit {ran['exit_code']})"
    result["untrusted"] = FROM_OTHERS
    result["message"] = f"Ran {named} on {answered.device_name}{happened}."
    return json.dumps(result, ensure_ascii=False)
