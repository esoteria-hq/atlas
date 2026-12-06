"""`RunComputerCommand`, `CheckComputerCommand` and `StopComputerCommand`: commands that change
the user's own computer, a Mac or a Windows PC, run as the user over `mac_commands`
(`commands.shell`, `.check`, `.stop`). Each computer's Execution setting (`store.mac_execution`)
decides the card: Ask every time raises the command's card (its Always allow and Never change the
setting), Always allow lets it through to Auto Review, which checks it as it runs
(`auto_review_gate.as_it_runs`), and Never allow refuses. The code floor refuses a deleting or
access-changing command first in every mode
(docs/adr/2026-11-02-atlas-runs-commands-that-change-the-users-computer.md)."""

import json

from atlas import files_computer
from atlas.connector_tiles import mac_app_tile
from atlas.devices.devices import Answered, Devices
from atlas.store import mac_execution
from atlas.tools.action_cards import ActionCard, Call, Line
from atlas.tools.action_decision.floor import COMPUTER_COMMAND_REFUSED, computer_command_refusal
from atlas.tools.arguments import count, text
from atlas.tools.computer_commands import COMMANDS, RUN_COMPUTER_COMMAND, chosen_computer
from atlas.tools.on_the_mac import ask_mac, used_last
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    JsonObject,
    OnTheMac,
    ToolContext,
    register,
    tool_error,
)
from atlas.tools.saved import kept
from atlas.tools.untrusted import FROM_OTHERS

_CONNECTOR = COMMANDS
DEFAULT_SECONDS = 60
# How long a background start waits for its first output unless told: it comes back at that output.
BACKGROUND_SECONDS = 10
# The device line's bounds (`atlas/api/contracts/mac_commands.py`).
MOST_SECONDS = 600
DEFAULT_WAIT = 30
_ANSWER_S = 15
_OUTPUT_CHARS = 12_000

ASKED_IN_A_CHAT = (
    "{mac} asks before each command, and nothing here can ask the user, so nothing ran. Ask in a"
    " chat, or the user can set Execution to Always allow in Atlas there, in the Commands drawer"
    f" ({mac_app_tile('Commands')})."
)
NEVER_ALLOWED = (
    "Commands that change {mac} are set to Never allow, so nothing ran. The user can change"
    " Execution in Atlas there, in the Commands drawer"
    f" ({mac_app_tile('Commands')})."
)


async def run_computer_command(args: JsonObject, context: ToolContext) -> str:
    command = text(args, "command")
    if command is None:
        return tool_error("command is required: what to run, as typed in the computer's shell.")
    if (refusal := computer_command_refusal(command)) is not None:
        return tool_error(COMPUTER_COMMAND_REFUSED[refusal])
    device = chosen_computer(args, context)
    if device is not None:
        mode = mac_execution.mode(context.database, device)
        # Never allow holds even for a card decided earlier.
        if mode == "never":
            return tool_error(NEVER_ALLOWED.format(mac=_name(context, device)))
        if mode == "ask" and context.reviewed_card_id is None:
            if context.prepare_review is None:
                return tool_error(ASKED_IN_A_CHAT.format(mac=_name(context, device)))
            return await context.prepare_review(RUN_COMPUTER_COMMAND, args, context)
    background = args.get("background") is True
    seconds = count(
        args, "timeout", BACKGROUND_SECONDS if background else DEFAULT_SECONDS, at_most=MOST_SECONDS
    )
    answered = await ask_mac(
        context,
        _CONNECTOR,
        "commands.shell",
        {
            "command": command,
            "seconds": seconds,
            "background": background,
            "cwd": text(args, "cwd"),
        },
        within_s=seconds + _ANSWER_S,
        device_id=device,
        changes=True,
    )
    if isinstance(answered, str):
        return answered
    ran = answered.result
    result = _shown(context, f"command {command}", ran)
    named = command if len(command) <= 80 else command[:79] + "…"
    if ran["running"]:
        happened = (
            f" in the background as job {ran['job_id']}: check it with CheckComputerCommand,"
            " stop it with StopComputerCommand"
        )
    elif ran["timed_out"]:
        happened = f": stopped after {seconds} s, its time limit"
    else:
        happened = f" (exit {ran['exit_code']})"
    return json.dumps(
        {
            **_on(answered),
            **result,
            "job_id": ran["job_id"],
            "message": f"Ran {named} on {answered.device_name}{happened}.",
        },
        ensure_ascii=False,
    )


async def check_computer_command(args: JsonObject, context: ToolContext) -> str:
    job_id = text(args, "job_id")
    if job_id is None:
        return tool_error(
            "job_id is required: the job RunComputerCommand started in the background."
        )
    seconds = count(args, "wait", DEFAULT_WAIT, at_most=MOST_SECONDS)
    answered = await ask_mac(
        context,
        _CONNECTOR,
        "commands.check",
        {"job_id": job_id, "seconds": seconds, "pattern": text(args, "pattern")},
        within_s=seconds + _ANSWER_S,
        device_id=text(args, "device_id") or used_last(context, _CONNECTOR),
        changes=False,
    )
    if isinstance(answered, str):
        return answered
    job = answered.result
    state = "still running" if job["running"] else f"ended (exit {job['exit_code']})"
    return json.dumps(
        {
            **_on(answered),
            **_shown(context, f"job {job_id}", job),
            "message": f"Job {job_id} on {answered.device_name} is {state}.",
        },
        ensure_ascii=False,
    )


async def stop_computer_command(args: JsonObject, context: ToolContext) -> str:
    job_id = text(args, "job_id")
    if job_id is None:
        return tool_error(
            "job_id is required: the job RunComputerCommand started in the background."
        )
    answered = await ask_mac(
        context,
        _CONNECTOR,
        "commands.stop",
        {"job_id": job_id},
        within_s=_ANSWER_S,
        device_id=text(args, "device_id") or used_last(context, _CONNECTOR),
        changes=True,
    )
    if isinstance(answered, str):
        return answered
    return json.dumps(
        {
            **_on(answered),
            **_shown(context, f"job {job_id}", answered.result),
            "message": f"Stopped job {job_id} on {answered.device_name}.",
        },
        ensure_ascii=False,
    )


def _on(answered: Answered) -> dict[str, str]:
    """The computer a command ran on, as its result names it: `computer`, never `mac`, since a
    Windows PC runs them too, and its `machineId`, which the next call passes to stay on it."""
    return {"computer": answered.device_name, "machineId": answered.device_id}


def _shown(context: ToolContext, label: str, ran: JsonObject) -> JsonObject:
    """What a command or job printed, its exit and whether it runs on, its output past
    `_OUTPUT_CHARS` kept whole for the session; marked as other people's words."""
    output = str(ran["output"])
    shown: JsonObject = {
        "exit_code": ran["exit_code"],
        "running": ran["running"],
        "output": output,
        "untrusted": FROM_OTHERS,
    }
    notes: list[str] = []
    if ran.get("cut"):
        notes.append("The computer sent only the start and end of what it printed.")
    if len(output) > _OUTPUT_CHARS:
        kept_output = kept(context, label, output, _OUTPUT_CHARS)
        shown |= {"output": kept_output.text, **kept_output.saved}
        if note := kept_output.saved.get("note"):
            notes.append(str(note))
    if notes:
        shown["note"] = " ".join(notes)
    return shown


def _card(call: Call) -> ActionCard:
    """A command's card names the computer it changes by the platform held with it: a Mac, a PC or
    a computer. A card held with none (an Auto Review block's) says a Mac while a Mac app runs the
    commands."""
    platform = call.target.get("platform")
    computer = (
        files_computer.of(platform)
        if isinstance(platform, str)
        else "Mac"
        if files_computer.commands_on_a_mac()
        else files_computer.word()
    )
    return ActionCard(
        files_computer.as_app(computer),
        f"Run a command on your {computer}",
        "Run",
        (Line("Command", "command"), Line("Folder", "cwd")),
        quiet=("device_id", "timeout"),
        no="Deny",
    )


def _name(context: ToolContext, device: str) -> str:
    devices = context.devices
    on = devices.switched_on(_CONNECTOR) if isinstance(devices, Devices) else []
    return next((each.name for each in on if each.device_id == device), "this computer")


_DEVICE = {
    "type": "string",
    "description": "The device_id of an earlier result, to stay on that computer; default the one"
    " the user used last.",
}
_JOB = {"type": "string", "description": "The job_id RunComputerCommand gave a background command."}

register(
    RUN_COMPUTER_COMMAND,
    {
        "description": (
            "Run one command on the user's own computer that may change it, as they would in"
            " their terminal: zsh with their own environment, tools and sign-ins on a Mac,"
            " their own shell (bash unless they chose another) on Linux, PowerShell on Windows."
            " Use it to install a tool, run or fix a script, build or test"
            " a project, use git, or change files in bulk when the user asked for it; to only read"
            " (another app's data, settings, logs) on a Mac, prefer Shell, which can't"
            " change anything. It starts in the user's home folder unless cwd names another. Each"
            " computer has the user's Execution setting: Ask every time (the user approves each"
            " command on its card), Always allow (Auto Review checks it as it runs) or Never"
            " allow. A command that deletes files or changes who has access is refused. With"
            " background it keeps running after the call (a dev server, a long build): its first"
            " seconds of output come back with a job_id for CheckComputerCommand and"
            " StopComputerCommand."
            " Returns output and exit status, or a job id if still running."
            " Never print, copy or send the user's passwords, keys or sign-ins."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "What to run, as typed in the shell."},
                "cwd": {
                    "type": "string",
                    "description": "The folder to start in (~ for the home folder); default ~.",
                },
                "timeout": {
                    "type": "integer",
                    "description": f"Seconds before it is stopped: default {DEFAULT_SECONDS}, at"
                    f" most {MOST_SECONDS}. With background, the longest to wait for its first"
                    f" output (default {BACKGROUND_SECONDS}): it comes back as soon as it prints.",
                },
                "background": {
                    "type": "boolean",
                    "description": "Keep it running after the call, as a job.",
                },
                "device_id": _DEVICE,
            },
            "required": ["command"],
        },
    },
    run_computer_command,
    needs=OnTheMac(_CONNECTOR),
    card=_card,
    namespace="computer",
    # A Mac or a Windows PC runs them, so its line names no computer.
    status="commands",
    step=("run", "a command on your computer"),
    # Only where the user's computer is Always allow: Ask every time puts the command before the
    # user on its own card instead (`computer_commands.through_auto_review`).
    effects=Effects(
        auto_review=AsItRuns("runs a command on the user's own computer, which can change it")
    ),
)
register(
    "CheckComputerCommand",
    {
        "description": (
            "Read what a background job RunComputerCommand started has printed so far, waiting up"
            " to wait seconds for pattern (a regular expression) to show or for the job to end."
            " Check only when your next step needs it. Returns output and job status. Not for"
            " stopping the job."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "job_id": _JOB,
                "wait": {
                    "type": "integer",
                    "description": f"Seconds to wait at most: default {DEFAULT_WAIT}, at most"
                    f" {MOST_SECONDS}.",
                },
                "pattern": {"type": "string", "description": "Stop waiting once this shows."},
                "device_id": _DEVICE,
            },
            "required": ["job_id"],
        },
    },
    check_computer_command,
    needs=OnTheMac(_CONNECTOR),
    namespace="computer",
    status="commands",
    step=("check", "a command on your computer"),
)
register(
    "StopComputerCommand",
    {
        "description": (
            "Stop a background job RunComputerCommand started, including its child processes."
            " Returns the job status. To read a running job, use CheckComputerCommand instead."
        ),
        "parameters": {
            "type": "object",
            "properties": {"job_id": _JOB, "device_id": _DEVICE},
            "required": ["job_id"],
        },
    },
    stop_computer_command,
    needs=OnTheMac(_CONNECTOR),
    namespace="computer",
    status="commands",
    step=("stop", "a command on your computer"),
)
