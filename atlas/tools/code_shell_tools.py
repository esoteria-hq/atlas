"""Atlas Code shell execution tools: `CodeShell` and `CodeTerminateJob`."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence

from pydantic import BaseModel, Field

from atlas.code_shell_policy import classify_shell_command
from atlas.store import code_sessions
from atlas.store.code_sessions import CodeSession
from atlas.tools import code_local_shell
from atlas.tools.action_cards import ActionCard, Line
from atlas.tools.arguments import exact_text, flag, text, whole_number
from atlas.tools.code_local_exec import WorkspaceBoundaryError
from atlas.tools.code_local_shell import ShellCheckOptions, ShellRunOptions
from atlas.tools.code_tools import (
    DeviceCall,
    ask_code_device,
    has_code_session_grant,
    session_or_error,
    shell_grant_key,
    use_device,
)
from atlas.tools.declarations import (
    ONLY_READS,
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    register,
)
from atlas.tools.tool_context import ToolContext
from atlas.tools.tool_outcome import tool_error
from atlas.tools.typed_tools import schema_from_model
from atlas.tools.untrusted import FROM_OTHERS

_SHELL_ANSWER_BUFFER_S = 15.0
_DEFAULT_SHELL_SECONDS = 120
_DEFAULT_CHECK_SECONDS = 30
# At most four minutes a call (the API's CODE_SHELL_MAX_SECONDS): a long build or test comes back
# inside the provider's five-minute prompt cache, so the next model call reads it warm.
_MAX_SHELL_SECONDS = 240


class CodeShellToolParams(BaseModel):
    command: str | None = Field(
        default=None,
        description="Shell command to execute inside the workspace. Omit when polling `job_id`.",
    )
    seconds: int | None = Field(
        default=None,
        ge=0,
        le=_MAX_SHELL_SECONDS,
        description=(
            f"Timeout or wait limit in seconds (default {_DEFAULT_SHELL_SECONDS}, "
            f"at most {_MAX_SHELL_SECONDS})."
        ),
    )
    background: bool | None = Field(
        default=None,
        description="When true, start the command as a background job and return its `job_id`.",
    )
    unsandboxed: bool | None = Field(
        default=None,
        description=(
            "When true, request execution outside the OS sandbox "
            "(requires approval outside auto mode)."
        ),
    )
    cwd: str | None = Field(
        default=None,
        description="Optional workspace-relative subdirectory to run the command in.",
    )
    job_id: str | None = Field(
        default=None,
        description="Existing background job identifier to poll instead of starting a new command.",
    )
    pattern: str | None = Field(
        default=None,
        description="With `job_id`, regex pattern to wait for in job output before returning.",
    )


class CodeTerminateJobToolParams(BaseModel):
    job_id: str = Field(description="Background shell job identifier returned by `CodeShell`.")


async def _check_shell_job(
    args: JsonObject,
    session: CodeSession,
    context: ToolContext,
    job_id: str,
) -> str:
    seconds = min(whole_number(args, "seconds", _DEFAULT_CHECK_SECONDS), _MAX_SHELL_SECONDS)
    pattern = exact_text(args, "pattern")
    if use_device(session, context):
        payload: JsonObject = {"job_id": job_id, "seconds": seconds, "pattern": pattern}
        call = DeviceCall("code.shell_check", payload, within_s=seconds + _SHELL_ANSWER_BUFFER_S)
        result = await ask_code_device(context, session, call)
        if isinstance(result, str):
            return result
    else:
        try:
            result = await code_local_shell.check_shell(
                job_id, ShellCheckOptions(seconds=seconds, pattern=pattern)
            )
        except (KeyError, ValueError, OSError) as err:
            return tool_error(str(err))
    return json.dumps({**result, "untrusted": FROM_OTHERS}, ensure_ascii=False)


async def _run_shell_command(
    session: CodeSession,
    context: ToolContext,
    command: str,
    opts: ShellRunOptions,
    *,
    is_mutating: bool,
) -> JsonObject | str:
    if use_device(session, context):
        payload: JsonObject = {
            "workspace": session.workspace_root,
            "command": command,
            "seconds": opts.seconds,
            "background": opts.background,
            "unsandboxed": opts.unsandboxed,
            "cwd": opts.cwd,
        }
        call = DeviceCall(
            "code.shell",
            payload,
            within_s=opts.seconds + _SHELL_ANSWER_BUFFER_S,
            changes=is_mutating,
        )
        return await ask_code_device(context, session, call)
    try:
        return await code_local_shell.run_shell(session.workspace_root, command, opts)
    except (
        WorkspaceBoundaryError,
        FileNotFoundError,
        NotADirectoryError,
        ValueError,
        OSError,
    ) as err:
        return tool_error(str(err))


def _unsandboxed_turn_marker(connection: sqlite3.Connection, session_id: str) -> str:
    row = connection.execute(
        "SELECT COUNT(*) FROM messages WHERE session_id = ? AND role = 'user' AND summary = 0",
        (session_id,),
    ).fetchone()
    user_msg_count = int(row[0]) if row is not None else 0
    return f"turn:{user_msg_count}"


def record_unsandboxed_denial(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    now: float,
) -> None:
    """Suppress further unsandboxed prompts for `session_id` until the user sends a new message."""
    turn_marker = _unsandboxed_turn_marker(connection, session_id)
    code_sessions.grant_session_allow(
        connection,
        session_id,
        "deny_unsandboxed",
        turn_marker,
        now=now,
    )


def _shell_has_session_grant(
    context: ToolContext,
    commands: Sequence[str],
    *,
    unsandboxed: bool,
) -> bool:
    if unsandboxed:
        return False
    if has_code_session_grant(context, "tool", "CodeShell"):
        return True
    cmd_key = shell_grant_key(commands)
    return bool(cmd_key) and has_code_session_grant(context, "shell_cmd", cmd_key)


async def _gate_shell_execution(
    session: CodeSession,
    args: JsonObject,
    context: ToolContext,
    command: str,
) -> tuple[str, bool] | str:
    classification = classify_shell_command(command)
    if classification.safety == "forbidden":
        return tool_error(
            f"Command refused: {classification.reason}",
            code="forbidden_command",
            safety=classification.safety,
        )
    unsandboxed = flag(args, "unsandboxed")
    is_mutating = classification.safety != "read_only" or unsandboxed
    if is_mutating and session.approval_mode == "plan":
        return tool_error(
            f"Session is in plan mode: mutating or unsandboxed command refused "
            f"({classification.reason}). Switch approval_mode to ask or auto to run it.",
            code="plan_mode",
            safety=classification.safety,
        )
    if unsandboxed and context.action.reviewed_card_id is None:
        turn_marker = _unsandboxed_turn_marker(context.database, context.session_id)
        if has_code_session_grant(context, "deny_unsandboxed", turn_marker):
            return tool_error(
                "Unsandboxed execution was already denied on this turn; do not ask again until "
                "the user sends a new message.",
                code="unsandboxed_denied",
            )
    if (
        is_mutating
        and session.approval_mode == "ask"
        and context.action.reviewed_card_id is None
        and context.decision.prepare_review is not None
        and not _shell_has_session_grant(context, classification.commands, unsandboxed=unsandboxed)
    ):
        return await context.decision.prepare_review("CodeShell", args, context)
    return classification.safety, is_mutating


async def code_shell(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session

    job_id = text(args, "job_id")
    command = text(args, "command")
    if job_id is not None and command is None:
        return await _check_shell_job(args, session, context, job_id)
    if command is None:
        return tool_error("Provide `command` to execute, or `job_id` to check a running job.")

    gated = await _gate_shell_execution(session, args, context, command)
    if isinstance(gated, str):
        return gated
    safety, is_mutating = gated

    background = flag(args, "background")
    default_seconds = 0 if background else _DEFAULT_SHELL_SECONDS
    opts = ShellRunOptions(
        seconds=min(whole_number(args, "seconds", default_seconds), _MAX_SHELL_SECONDS),
        background=background,
        unsandboxed=flag(args, "unsandboxed"),
        cwd=text(args, "cwd"),
        on_output=context.run_state.emit_output,
    )
    result = await _run_shell_command(session, context, command, opts, is_mutating=is_mutating)
    if isinstance(result, str):
        return result
    return json.dumps(
        {**result, "safety": safety, "untrusted": FROM_OTHERS},
        ensure_ascii=False,
    )


async def code_terminate_job(args: JsonObject, context: ToolContext) -> str:
    session = session_or_error(context)
    if isinstance(session, str):
        return session
    job_id = text(args, "job_id")
    if job_id is None:
        return tool_error("job_id is required.")

    if use_device(session, context):
        call = DeviceCall(
            "code.shell_stop",
            {"job_id": job_id},
            within_s=_SHELL_ANSWER_BUFFER_S,
            changes=True,
        )
        result = await ask_code_device(context, session, call)
        if isinstance(result, str):
            return result
    else:
        try:
            result = await code_local_shell.stop_shell(job_id)
        except (KeyError, OSError) as err:
            return tool_error(str(err))

    return json.dumps(result, ensure_ascii=False)


def _shell_only_reads(args: JsonObject) -> bool:
    if flag(args, "unsandboxed"):
        return False
    command = text(args, "command")
    if command is None:
        return True
    return classify_shell_command(command).safety == "read_only"


def _shell_mutates(args: JsonObject) -> bool:
    return not _shell_only_reads(args)


register(
    "CodeShell",
    schema_from_model(
        "Run a shell command inside the bound workspace (sandboxed by default) or poll a running "
        "background job via `job_id`. Do not use for reading, searching, or editing files when "
        "`CodeRead`, `CodeGrep`, `CodeGlob`, `CodeEdit`, or `CodeWrite` apply, and never use "
        "`curl` or `wget` (use `WebFetch` or `WebSearch` instead). Read-only allowlisted "
        "commands run automatically; mutating or unsandboxed commands follow the session's "
        "approval mode. Returns exit code, output, running state, job_id, and any spilled path.",
        CodeShellToolParams,
    ),
    code_shell,
    card=ActionCard(
        "Atlas Code",
        "Run a command in your workspace",
        "Run",
        (
            Line("Command", "command", shown=lambda v: v if isinstance(v, str) and v else None),
            Line("Folder", "cwd"),
            Line("Unsandboxed", "unsandboxed"),
        ),
        quiet=("seconds", "background", "job_id", "pattern"),
        no="Deny",
    ),
    namespace="atlas",
    step=("run", "a workspace command"),
    status="commands",
    effects=Effects(
        review="mixed",
        auto_review=AsItRuns(
            "runs a mutating or unsandboxed shell command inside the Atlas Code workspace",
            only_looks=_shell_only_reads,
        ),
    ),
    in_a_run=InARun(progress=_shell_mutates, failure_tolerant=True),
    from_others=True,
)

register(
    "CodeTerminateJob",
    schema_from_model(
        "Terminate a running Atlas Code background shell job and its process group. Not for "
        "reading output from a running job (use `CodeShell` with `job_id` instead). Returns "
        "stop confirmation, captured output, and exit code.",
        CodeTerminateJobToolParams,
    ),
    code_terminate_job,
    namespace="atlas",
    step=("stop", "a workspace command"),
    status="commands",
    effects=ONLY_READS,
)
