"""`Shell` and `AwaitShell`: a command on the cloud computer (Atlas's own machine,
`atlas.integrations.cloud_computer`), or with a `machineId` on one of the user's computers
(`mac_commands`). On the cloud computer a command blocks the call for `block_until_ms`, then
carries on in the background, followed until its run is told how it ended
(`store.background_commands`); `AwaitShell` waits on it, reads it or stops it. Its long output
comes back as its start and end, saved whole in `saved/` for `Read`.

Shell stays listed with no cloud computer: without a `machineId` it then answers with what to do
instead."""

import asyncio
import hashlib
import json
import math
import re
import shlex
import time

from atlas import files_computer
from atlas.config import cloud_capabilities
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    CommandRun,
    NoAnswer,
    cloud_computer_configured,
)
from atlas.integrations.cloud_computer_answers import Unreachable
from atlas.integrations.cloud_computer_turns import ASK_AGAIN_AFTER
from atlas.store import background_commands
from atlas.tools.action_cards import ActionCard, Call, Line
from atlas.tools.arguments import flag, text
from atlas.tools.cloud_computer_asks import (
    STOPPED,
    Stopped,
    ask_cloud_computer,
    run_asker,
    saved_secrets,
)
from atlas.tools.computer_cards import APP
from atlas.tools.mac_commands import ON_THE_MAC, run_on_mac
from atlas.tools.no_cloud_computer import no_computer_for_commands
from atlas.tools.on_the_mac import wait_a_while
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    Step,
    ToolContext,
    Words,
    register,
    tool_error,
)
from atlas.tools.saved import kept
from atlas.tools.tool_effects import on_users_computer

# The limits on how long a call blocks: Shell's before its command goes to the background,
# AwaitShell's on one wait.
DEFAULT_BLOCK_MS = 30_000
MOST_BLOCK_MS = 780_000
MOST_AWAIT_MS = 7_140_000
# Command output returned at once; longer output is retained for Read.
OUTPUT_CHARS = 12_000
# How long a command started straight into the background is given to say its first words (a
# server's "listening on").
_FIRST_WORDS = 3.0
# Past its time limit, how long a background command's receipt is still read for how it ended.
_READ_ALLOWANCE = 300
# How often AwaitShell reads a running command's receipt.
_LOOK_AGAIN_S = 1.0


def _block_ms(args: JsonObject, most: int) -> int:
    """`block_until_ms` as a whole number of milliseconds within 0..`most`; the default when
    missing or not a number."""
    value = args.get("block_until_ms")
    if isinstance(value, bool) or not isinstance(value, int | float):
        return min(DEFAULT_BLOCK_MS, most)
    return min(max(int(value), 0), most)


def _in_folder(command: str, args: JsonObject) -> str:
    """`command` run in its `working_directory`, when it names one."""
    folder = text(args, "working_directory")
    return f"cd {shlex.quote(folder)} && {command}" if folder else command


async def shell(args: JsonObject, context: ToolContext) -> str:
    command = text(args, "command")
    if command is None:
        if text(args, "command_id"):
            return tool_error("Read or stop a background command with AwaitShell and its shell_id.")
        return tool_error("Give the `command` to run.")
    if text(args, "machineId"):
        block_ms = _block_ms(args, MOST_BLOCK_MS)
        return await run_on_mac(_in_folder(command, args), block_ms, args, context)
    if context.cloud_computer is None or not cloud_computer_configured():
        return tool_error(no_computer_for_commands(context.database))
    return await _on_the_cloud_computer(_in_folder(command, args), args, context)


async def _on_the_cloud_computer(command: str, args: JsonObject, context: ToolContext) -> str:
    block_ms = _block_ms(args, MOST_BLOCK_MS)
    ceiling = cloud_capabilities().command_seconds
    if context.task is None:
        # Nothing follows a command once a call outside a task answers: it runs within its block.
        if block_ms == 0:
            return tool_error("A background command needs a task to belong to.")
        return await _foreground(command, min(math.ceil(block_ms / 1000), ceiling), context)
    identity = hashlib.sha256(f"{context.task.id}\0{context.tool_call_id}".encode()).hexdigest()
    watch = text(args, "watch")
    if block_ms == 0:
        return await _start_background(command, ceiling, identity, watch, context)
    # real clock: the time limit the model set on a command
    deadline = time.monotonic() + block_ms / 1000
    try:
        try:
            answer = await _start(command, ceiling, identity, watch, context)
        except NoAnswer:
            # The start may have been heard: the same identity answers its receipt, never a
            # second run.
            answer = await _start(command, ceiling, identity, watch, context)
        while answer.get("status") == "running":
            # real clock: the time limit the model set on a command
            left = deadline - time.monotonic()
            if left <= 0:
                return await _moved_to_background(
                    command, ceiling, identity, watch, block_ms, context
                )
            await asyncio.sleep(min(ASK_AGAIN_AFTER, left))  # noqa: TID251 - polls a running command until its time limit
            try:
                answer = await ask_cloud_computer(
                    context, lambda computer, asker: computer.command_status(identity, asker)
                )
            except (NoAnswer, Unreachable):
                # A lost read says nothing about the command: read its receipt again.
                continue
        if answer.get("status") == "unknown":
            raise NoAnswer(str(answer.get("output") or "The command's outcome is unknown."))
    except CloudComputerError as error:
        return tool_error(str(error), uncertain=isinstance(error, NoAnswer))
    except Stopped:
        return await _stopped(context)
    exit_code = answer.get("exit_code")
    ran = CommandRun(
        exit_code=exit_code if isinstance(exit_code, int) else None,
        output=str(answer.get("output", "")),
        timed_out=answer.get("timed_out") is True,
        stopped=answer.get("stopped") is True,
        cut=answer.get("cut") is True,
    )
    return json.dumps(_command_result(context, command, ran, ceiling), ensure_ascii=False)


async def _start(
    command: str, time_limit: int, identity: str, watch: str | None, context: ToolContext
) -> JsonObject:
    """Start the command under its identity: its receipt so far."""
    return await ask_cloud_computer(
        context,
        lambda computer, asker: computer.start_command(
            command,
            time_limit,
            asker,
            identity,
            watch,
            cli_logins=True,
            secrets=saved_secrets(context),
        ),
    )


async def _foreground(command: str, time_limit: int, context: ToolContext) -> str:
    try:
        ran = await ask_cloud_computer(
            context,
            lambda computer, asker: computer.run(
                command, time_limit, asker, cli_logins=True, secrets=saved_secrets(context)
            ),
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return await _stopped(context)
    return json.dumps(_command_result(context, command, ran, time_limit), ensure_ascii=False)


async def _stopped(context: ToolContext) -> str:
    computer = context.cloud_computer
    if isinstance(computer, CloudComputer):
        await computer.stop_commands(run_asker(context))
    return tool_error(STOPPED)


def _follow(
    command: str, time_limit: int, identity: str, watch: str | None, context: ToolContext
) -> None:
    """Follow the command from now on, so its run is told when it ends or prints a line
    matching its `watch`."""
    if context.task:
        now = context.clock().timestamp()
        background_commands.started(
            context.database,
            identity,
            context.task.id,
            command,
            watch,
            give_up_at=now + time_limit + _READ_ALLOWANCE,
            now=now,
        )


async def _moved_to_background(
    command: str,
    time_limit: int,
    identity: str,
    watch: str | None,
    block_ms: int,
    context: ToolContext,
) -> str:
    """A command still running once its block ran out: followed from now on, answered with its
    shell_id and output so far."""
    _follow(command, time_limit, identity, watch, context)
    try:
        status = await ask_cloud_computer(
            context, lambda computer, asker: computer.command_status(identity, asker)
        )
    except (CloudComputerError, Stopped):
        status = {"status": "running"}
    background_commands.heard(context.database, identity, status)
    if status.get("status") != "running":
        return json.dumps(_status_result(identity, status), ensure_ascii=False)
    named = _named(command)
    return json.dumps(
        {
            **_status_result(identity, status),
            "message": f"{named} was still running after {block_ms / 1000:g} s, so it carries on"
            f" in the background, up to {time_limit} s. You'll be told when it ends: wait on it"
            " with AwaitShell and this shell_id only when your next step needs its result.",
        },
        ensure_ascii=False,
    )


async def _start_background(
    command: str, time_limit: int, identity: str, watch: str | None, context: ToolContext
) -> str:
    """Start a command straight into the background (`block_until_ms` 0), as an agent's shell runs
    a dev server: answer its shell_id and first output. One whose start went unanswered, which
    may have started, is followed all the same."""
    try:
        await ask_cloud_computer(
            context,
            lambda computer, asker: computer.start_command(
                command,
                time_limit,
                asker,
                identity,
                watch,
                cli_logins=True,
                secrets=saved_secrets(context),
            ),
        )
        _follow(command, time_limit, identity, watch, context)
        await asyncio.sleep(_FIRST_WORDS)  # noqa: TID251 - gives a started command time to print
        status = await ask_cloud_computer(
            context, lambda computer, asker: computer.command_status(identity, asker)
        )
        background_commands.heard(context.database, identity, status)
        if status.get("status") == "unknown":
            raise NoAnswer(str(status.get("output") or "The command outcome is unknown."))
    except NoAnswer as error:
        _follow(command, time_limit, identity, watch, context)
        return tool_error(
            f"{error} Read its saved receipt with AwaitShell and shell_id {identity}; do not"
            " start the command again. If it started, you'll be told when it ends.",
            uncertain=True,
            shell_id=identity,
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    told = "when it ends" + (" and when it prints a line matching your watch" if watch else "")
    return json.dumps(
        {
            **_status_result(identity, status),
            "message": f"Started {_named(command)} in the background; it runs up to"
            f" {time_limit} s. You'll be told {told}, so there's no need to keep checking it."
            " Read its output sooner, or stop it, with AwaitShell and this shell_id.",
        },
        ensure_ascii=False,
    )


async def await_shell(args: JsonObject, context: ToolContext) -> str:
    shell_id = text(args, "shell_id")
    block_ms = _block_ms(args, MOST_AWAIT_MS)
    if shell_id is None:
        if block_ms == 0:
            return tool_error("block_until_ms is 0 only with a shell_id, to read it at once.")
        if await wait_a_while(context, block_ms / 1000):
            return tool_error("Atlas stopped waiting: the user pressed Stop.")
        return json.dumps({"message": f"Waited {block_ms / 1000:g} s."})
    if text(args, "machineId"):
        return tool_error(
            "A command on the user's Mac never goes to the background: Shell answers it whole."
        )
    given = text(args, "pattern")
    try:
        pattern = re.compile(given, re.MULTILINE) if given else None
    except re.error as error:
        return tool_error(f"pattern isn't a regular expression: {error}.")
    status: JsonObject = {}
    matched = False
    try:
        if flag(args, "stop"):
            await ask_cloud_computer(
                context, lambda computer, asker: computer.stop_command(shell_id, asker)
            )
        looks = max(1, math.ceil(block_ms / 1000 / _LOOK_AGAIN_S))
        for look in range(looks):
            status = await ask_cloud_computer(
                context, lambda computer, asker: computer.command_status(shell_id, asker)
            )
            output = str(status.get("output") or "")
            matched = pattern is not None and pattern.search(output) is not None
            if status.get("status") != "running" or matched or look == looks - 1:
                break
            if await wait_a_while(context, _LOOK_AGAIN_S):
                return tool_error("Atlas stopped waiting: the user pressed Stop.")
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    background_commands.heard(context.database, shell_id, status)
    result = _status_result(shell_id, status)
    if pattern is not None:
        result["matched"] = matched
    return json.dumps(result, ensure_ascii=False)


def _status_result(shell_id: str, status: JsonObject) -> JsonObject:
    running = status.get("status") == "running"
    return {
        "shell_id": shell_id,
        "status": status.get("status"),
        "finished": not running,
        "exit_code": status.get("exit_code"),
        "output": str(status.get("output") or "")[-OUTPUT_CHARS:],
        **({"watched": status["watched"]} if status.get("watched") else {}),
    }


def _named(command: str) -> str:
    return command if len(command) <= 80 else command[:79] + "…"


def _command_result(
    context: ToolContext, command: str, ran: CommandRun, time_limit: int | None = None
) -> JsonObject:
    if ran.timed_out:
        happened = f": killed after {time_limit} s, its time limit" if time_limit else ": killed"
    elif ran.stopped:
        happened = ": stopped"
    else:
        happened = f" (exit {ran.exit_code})"
    result: JsonObject = {"exit_code": ran.exit_code, "output": ran.output}
    if len(ran.output) > OUTPUT_CHARS:
        shown = kept(context, f"shell {command}", ran.output, OUTPUT_CHARS)
        result |= {"output": shown.text, **shown.saved}
    if ran.cut:
        note = result.get("note")
        more = (
            "The cloud computer kept only the start of the output; write it to a file there to"
            " keep all of it."
        )
        result["note"] = f"{note} {more}" if isinstance(note, str) else more
    result["message"] = f"Ran {_named(command)}{happened}."
    return result


_MACHINE_ID: JsonObject = {
    "type": "string",
    "description": "Registered machine identifier, from ListMachines. Omit for the cloud computer.",
}

# What Shell does anywhere, before what a command on a Mac does (`ON_THE_MAC`).
_RUNS = (
    "Executes a given command in a shell session with optional foreground timeout.\n\n"
    "Use it for commands, scripts, installs, and creating or converting files. Read files"
    " with Read rather than `cat`, `head`, or `tail`, search file contents with `rg` rather"
    " than `grep` or `find`, and wait for a background command with AwaitShell rather than"
    " `sleep`. Before a destructive git step (force-pushing, skipping hooks with"
    " `--no-verify`, amending or rebasing commits that are already pushed, `reset --hard`),"
    " tell the user what it would overwrite and get their confirmation first, even when they"
    " asked for it.\n\n"
    "- Do not truncate output with `head`, `tail`, or `sed -n` solely to limit its size;"
    " large output comes back as its start and end and is saved whole in saved/ for Read.\n"
    "- Run independent commands as parallel Shell calls. Chain dependent commands with"
    " `&&`.\n\n"
)
# Offered only while a Mac app runs Shell's commands (`files_computer.commands_on_a_mac`): no other
# computer runs them, so elsewhere the model is never told to pass a machineId.
_ON_A_MACHINE = (
    "Omit machineId to run on your cloud computer. To run on one of the user's computers"
    " instead, call ListMachines and pass its machineId. Machine-targeted commands use that"
    " computer's filesystem and require the user's local-tool approval.\n\n"
)
_ON_THE_CLOUD_COMPUTER = (
    "On the cloud computer a command starts in this task's folder in the home folder"
    " (/data/home, shown as ~), with public internet access (private and infrastructure"
    " addresses are blocked), python3, Node, ffmpeg and ripgrep; files the browser"
    " downloaded are in ~/downloads. A command still running when block_until_ms runs out"
    " carries on in the background, and you are told when it ends, with its output, and"
    " when it prints a line matching its watch, even after your reply: carry on with other"
    " work or finish your reply instead of checking it. Stop a server you no longer need with"
    " AwaitShell. gh, glab and npm stay signed in here for every later task: when one would"
    " help and isn't, start its login yourself in the background (gh auth login --hostname"
    " github.com --git-protocol https --web, watching 'one-time code'). The user gives the"
    " code, password, 2FA or approval on the Screen, at the approval page in the browser: in"
    " the user's chat, hand it over with RequestTakeOver, naming the code; a Subagent opens"
    " the page and reports the step blocked, naming the code, for its parent to hand over. A"
    " login that asks in the terminal itself is typed by the user in the Screen's Terminal."
    " Never type them yourself. A CLI login is for reads and work the user asked for"
    " directly, never to get around an action your own tools"
    " refused; your GitHub tools stay first for GitHub writes. Saved secrets are available"
    " as environment variables. If a needed $NAME is missing, find RequestSecret in the user's"
    " chat; elsewhere (a routine, a Subagent) carry on without it and name the missing $NAME."
    " Never print, copy or send its value. Returns the exit code and"
    " output, or the shell_id of a command that went to the background."
)

_SHELL: JsonObject = {
    "description": f"{_RUNS}{_ON_A_MACHINE}{_ON_THE_CLOUD_COMPUTER}\n\n{ON_THE_MAC}",
    "parameters": {
        "type": "object",
        "properties": {
            "command": {"type": "string", "description": "The command to execute. Required."},
            "working_directory": {
                "type": "string",
                "description": "The absolute path to the working directory to execute the command"
                " in (defaults to current directory)",
            },
            "block_until_ms": {
                "type": "number",
                "maximum": MOST_BLOCK_MS,
                "description": "How long to block and wait for the command to complete before"
                " moving it to background (in milliseconds). Defaults to 30000ms (30 seconds)."
                " Set to 0 to immediately run the command in the background. The timer includes"
                " the shell startup time. Must not exceed 780000ms (13 minutes), the per-call"
                " limit.",
            },
            # Shell's `description`: read by Auto Review in the call's arguments, never run.
            "description": {
                "type": "string",
                "description": "Very short phrase naming what this command does; shown to the"
                ' user after the word "Ran". Avoid leading with verbs or using trailing periods',
            },
            "watch": {
                "type": "string",
                "description": "On the cloud computer, for a command that may go to the"
                " background: plain text to look for in an output line, any case, with | between"
                " alternatives, such as 'Listening on|ERROR' (not a regular expression); you are"
                " told the first line holding it, once.",
            },
            "machineId": _MACHINE_ID,
        },
        "required": ["command"],
    },
}
# Shell where no Mac app runs its commands: the cloud computer's alone.
_SHELL_ON_THE_CLOUD_COMPUTER: JsonObject = {
    "description": f"{_RUNS}{_ON_THE_CLOUD_COMPUTER}",
    "parameters": {
        **_SHELL["parameters"],
        "properties": {
            name: field
            for name, field in _SHELL["parameters"]["properties"].items()
            if name != "machineId"
        },
    },
}

_AWAIT_SHELL: JsonObject = {
    "description": (
        "Check or poll a backgrounded shell job. For work that does not have a shell id, you can"
        " omit the shell_id arg to sleep for the full `block_until_ms` duration (prefer this over"
        " sleeping in the shell, because it renders nicely to the user). At the end of your"
        " turn, you will be notified about any unawaited jobs that completed. If you think a job"
        " completed (e.g. because you killed it), observe it with AwaitShell to skip the"
        " notification, because stale notifications can confuse the user.\n\n"
        "Prefer NOT to poll reflexively with AwaitShell. Multitask on independent work while"
        " backgrounded jobs run, or finish your turn and rely on the end-of-turn completion"
        " notification. Poll with AwaitShell only when one of the following is true:\n"
        "- Your very next step is blocked on this specific job's result and you have no other"
        " productive work to do, OR\n"
        "- The task requires close monitoring (see shell guidance below).\n"
        "- NEVER USE THIS TO POLL OR WAIT VACUOUSLY FOR A SUBAGENT LAUNCHED WITH THE Task TOOL"
        " — rely on the end-of-turn completion notification instead (it is delivered as soon as"
        " the subagent finishes; guessing a wait time is inefficient).\n"
        "- Shell: only poll with AwaitShell when the command requires close monitoring. Close"
        " monitoring means a long-running job that can silently hang, degrade, or need a course"
        " correction before it completes — e.g. training runs, eval runs, deployments, long"
        " builds, datagen pipelines, DB migrations, large data transfers. For fire-and-forget"
        " commands (tests, installs, dev servers/watchers, short scripts, etc.) the completion"
        " notification is enough — start them, keep working, and only poll with AwaitShell"
        " later if you end up blocked on the result.\n"
        "- Shell close-monitoring guidance (only applies in the close-monitoring case above):\n"
        "  - HARD STOPPING CONSTRAINT: once you've decided to actively poll, don't stop until"
        " (a) the job terminates, (b) the command reaches a healthy steady state (only for"
        " non-terminating commands, e.g. dev server/watcher), or (c) the command is hung —"
        " follow the hang guidance below.\n"
        "  - Waiting until a regex matches the output can be useful for e.g. known"
        " startup/status/error logs.\n"
        "  - Size `block_until_ms` to the command's expected runtime. When waiting further,"
        " avoid round 5-minute waits: prefer slices of 60–270s (keeps prompt cache warm) or"
        " 1200s+ (one cache miss buys a long wait).\n"
        "  - If the command is taking longer than expected and appears hung (use judgment based"
        " on command type), stop it with stop. If possible, fix the hang and proceed.\n\n"
        "Commands on the user's computers never go to the background, so they never need this."
        " Returns the command's status, whether it finished, its exit code and the end of its"
        " output."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "block_until_ms": {
                "type": "number",
                "maximum": MOST_AWAIT_MS,
                "description": "Max sleep time to block before returning (in milliseconds)."
                " Defaults to 30000ms. Set to 0 only together with shell_id, for a non-blocking"
                " status check of that shell. Must not exceed 7140000 (119 minutes).",
            },
            "machineId": {
                "type": "string",
                "description": "Registered machine identifier. Commands on the user's computers"
                " never go to the background, so leave it out.",
            },
            "pattern": {
                "type": "string",
                "description": "Block until the regex matches stdout/stderr stream (or task"
                " completes). Matches anywhere in the shell output, not just new output."
                " Accepts Python regex patterns (compiled with the multiline flag).",
            },
            "shell_id": {
                "type": "string",
                "description": "Optional shell id to poll. If omitted, this tool sleeps for the"
                " full block_until_ms duration and then returns. Required when block_until_ms is"
                " 0.",
            },
            "stop": {
                "type": "boolean",
                "description": "With shell_id: stop the command first, then answer how it ended.",
            },
        },
    },
}


def _on_the_users_computer(arguments: JsonObject) -> bool:
    """Whether the command runs on one of the user's computers, read-only in its sealed box
    behind the user's own Allow there (`on_users_computer`), which Auto Review leaves alone."""
    return on_users_computer("Shell", arguments)


def _card(call: Call) -> ActionCard:
    """A command's card names the computer it runs on: the user's Mac its `machineId` names, or
    the cloud computer."""
    on_the_mac = text(call.arguments, "machineId") is not None
    return ActionCard(
        "Mac" if on_the_mac else APP,
        f"Run a command on your {'Mac' if on_the_mac else 'cloud computer'}",
        "Run",
        (Line("Command", "command"), Line("In", "working_directory")),
    )


def _offered(_toolset: str) -> JsonObject:
    """Shell's schema, with its machineId and what a command on a Mac does only while a Mac app
    runs Shell's commands (`files_computer.commands_on_a_mac`)."""
    return _SHELL if files_computer.commands_on_a_mac() else _SHELL_ON_THE_CLOUD_COMPUTER


def _ran_on(arguments: JsonObject) -> Words | None:
    """A command on one of the user's computers: the Mac while a Mac app runs commands, else the
    computer Files reads, a PC where a Windows app runs them."""
    if text(arguments, "machineId") is None:
        return None
    computer = "Mac" if files_computer.commands_on_a_mac() else files_computer.word()
    return ("run", f"a command on your {computer}")


register(
    "Shell",
    _SHELL,
    shell,
    in_toolset=_offered,
    device="cloud computer",
    card=_card,
    namespace="cloud-computer",
    step=Step(
        ("run", "a command on the cloud computer"),
        about=_ran_on,
    ),
    status="commands",
    effects=Effects(
        scope_checked=True,
        review="mixed",
        may_run_on_users_computer=True,
        # Every Shell call is reviewed; a skill's helper is one command, reviewed once as it
        # starts.
        auto_review=AsItRuns(
            "runs a command on the cloud computer", only_looks=_on_the_users_computer
        ),
    ),
    in_a_run=InARun(progress=True, failure_tolerant=True),
)
register(
    "AwaitShell",
    _AWAIT_SHELL,
    await_shell,
    check_fn=cloud_computer_configured,
    device="cloud computer",
    namespace="cloud-computer",
    step=("wait", "for a command on the cloud computer"),
    status="commands",
    in_a_run=InARun(honest_waiting=True),
)
