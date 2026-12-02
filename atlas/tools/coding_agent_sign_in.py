"""`CodingAgent` action `sign_in`: the user's Codex signs in on the cloud computer once, by the
device sign-in its command line offers (`codex login --device-auth`, ticket 01), which needs no
browser on the machine. The cloud computer starts it as a command of the asking task (installing
Codex first on its first use), and the run follows it as a background command
(`store.background_commands`): this call waits for the address to open and the one-time code,
which the run shows the user in the chat; the user opens it on any device and enters the code
there, and the command's end wakes the run, which launches the job again. The sign-in is kept on
the cloud computer with the user's command-line logins, for every later Codex job; the engine never
sees it. The address and the code are all the model sees: the code is single-use, for the user to
type on OpenAI's own page, and expires in 15 minutes.

Claude Code has no sign-in there (only the user's Claude API key, through `RequestSecret`)."""

import hashlib
import json
import re
from collections.abc import Mapping

from atlas.coding_agent_kinds import KINDS, users
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    NoAnswer,
    cloud_computer_configured,
)
from atlas.integrations.cloud_computer_answers import Unreachable
from atlas.store import background_commands
from atlas.tools.arguments import text
from atlas.tools.cloud_computer_asks import STOPPED, Stopped, ask_cloud_computer
from atlas.tools.coding_agent_choice import switched_off
from atlas.tools.no_cloud_computer import NO_CLOUD_COMPUTER
from atlas.tools.on_the_mac import wait_a_while
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

# What the run follows the sign-in as: its command, as the run is told of it when it ends.
COMMAND = "codex login --device-auth"
# How long the cloud computer gives the sign-in (its code lasts 15 minutes, after Codex's first
# install), and past that how long its receipt is still read.
_SIGN_IN_SECONDS = 30 * 60
_READ_ALLOWANCE = 300
# How long this call waits for the address and code (Codex's first install comes first), and how
# often it reads the command's receipt meanwhile.
WAITS_S = 150.0
LOOK_AGAIN_S = 1.0
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_ADDRESS = re.compile(r"https://auth\.openai\.com/\S+")
_CODE = re.compile(r"\b[A-Z0-9]{4}-[A-Z0-9]{4,6}\b")
_CLAUDE_CODE = (
    "Claude Code doesn't sign in on the cloud computer: it works there with the user's Claude API"
    " key. Ask for it with RequestSecret (name ANTHROPIC_API_KEY), never in the chat."
)


async def sign_in(args: JsonObject, context: ToolContext) -> str:
    agent = users(text(args, "agent"))
    if agent is not None and not KINDS[agent].signs_in:
        return tool_error(_CLAUDE_CODE)
    if agent is None:
        return tool_error("Give agent: codex, the coding agent the user signs in to.")
    if (off := switched_off(agent)) is not None:
        return tool_error(off)
    task = context.task
    if task is None:
        return tool_error("A sign-in needs a task to belong to.")
    if not isinstance(context.cloud_computer, CloudComputer) or not cloud_computer_configured():
        return tool_error(NO_CLOUD_COMPUTER)
    digest = hashlib.sha256(f"{task.id}\0{context.tool_call_id}".encode()).hexdigest()
    identity = f"codex-sign-in-{digest[:24]}"
    now = context.clock().timestamp()
    try:
        status = await ask_cloud_computer(
            context,
            lambda computer, asker: computer.coding_jobs.sign_in(agent, identity, asker),
        )
    except NoAnswer as error:
        # It may have started: followed all the same, and read by its id, never started twice.
        _followed(identity, context, now)
        return tool_error(
            f"{error} Read the sign-in with AwaitShell and shell_id {identity}; don't start it"
            " again.",
            uncertain=True,
            shell_id=identity,
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    _followed(identity, context, now)
    try:
        status = await _until_shown(identity, status, context)
    except Stopped:
        return tool_error(STOPPED)
    background_commands.heard(context.database, identity, status)
    return json.dumps(_said(identity, status), ensure_ascii=False)


def _followed(identity: str, context: ToolContext, now: float) -> None:
    """Follow the sign-in as a background command of the task, so its end wakes the run."""
    assert context.task is not None
    background_commands.started(
        context.database,
        identity,
        context.task.id,
        COMMAND,
        None,
        give_up_at=now + _SIGN_IN_SECONDS + _READ_ALLOWANCE,
        now=now,
    )


async def _until_shown(
    identity: str, status: Mapping[str, object], context: ToolContext
) -> Mapping[str, object]:
    """The sign-in's receipt once it shows the address and code, has ended, or this call's wait
    runs out (Codex still installing), each look a while later on the providers' clock."""
    for _ in range(round(WAITS_S / LOOK_AGAIN_S)):
        if status.get("status") != "running" or _shown(str(status.get("output") or "")) is not None:
            break
        if await wait_a_while(context, LOOK_AGAIN_S):
            raise Stopped
        try:
            status = await ask_cloud_computer(
                context, lambda computer, asker: computer.command_status(identity, asker)
            )
        except (NoAnswer, Unreachable, CloudComputerError):
            continue
    return status


def _said(identity: str, status: Mapping[str, object]) -> JsonObject:
    output = _ANSI.sub("", str(status.get("output") or ""))
    if (shown := _shown(output)) is not None:
        address, code = shown
        return {
            "url": address,
            "code": code,
            "shell_id": identity,
            "message": f"Show the user, in a short message, the link {address} and the one-time"
            f" code {code}: they open the link on any device, sign in to their ChatGPT account"
            " and enter the code there within 15 minutes. Their sign-in is kept on the cloud"
            " computer for every later Codex job. You're told when the sign-in ends: then launch"
            " the job again. Don't wait on it yourself.",
        }
    if status.get("status") == "running":
        return {
            "shell_id": identity,
            "message": "Codex is still being installed on the cloud computer before its sign-in"
            " (the first time only). Wait for the link and code with AwaitShell, this shell_id"
            " and pattern 'auth.openai.com', then show them to the user.",
        }
    if status.get("exit_code") == 0:
        return {
            "shell_id": identity,
            "signed_in": True,
            "message": "Codex is signed in on the cloud computer. Launch the job again.",
        }
    return {
        "shell_id": identity,
        "error": "The sign-in ended without signing Codex in: "
        + (output.strip()[-600:] or "it said nothing.")
        + " Tell the user, and offer to start it again, to save an OpenAI API key with"
        " RequestSecret (name OPENAI_API_KEY), or to hand the job to Atlas's coding agent.",
    }


def _shown(output: str) -> tuple[str, str] | None:
    """The address to open and the one-time code, once the sign-in's output shows both."""
    plain = _ANSI.sub("", output)
    address, code = _ADDRESS.search(plain), _CODE.search(plain)
    return (address.group(0), code.group(0)) if address and code else None
