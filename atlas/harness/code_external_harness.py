"""Async subprocess runner for external Atlas Code harnesses (`claude_code`, `codex`, `pi`, and
`acp:*`): scrubbed child environment, `process_families.Family` lifecycle, `RunControl` stop
handling, turn checkpoints, resuming the program's own conversation (`store.code_program_sessions`)
or telling it what it missed (`code_handover`), and SQLite message persistence."""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import aclosing, suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from atlas import config_coding_agents, paths, process_families
from atlas.coding_agent_kinds import ATLAS
from atlas.config_coding_agents import CodeHarnessDescriptor
from atlas.files_computer import ENGINE_MACHINE_ID
from atlas.harness import code_handover, code_run, plan_limit, plan_usage
from atlas.harness.code_external_drivers import (
    DriverEvent,
    DriverParser,
    SessionCaptured,
    StdinWrite,
    TextEvent,
    ThoughtEvent,
    ToolBeginEvent,
    ToolDeltaEvent,
    ToolEndEvent,
    TurnDoneEvent,
    TurnLaunchConfig,
    build_driver,
)
from atlas.harness.code_program_json import JsonObject
from atlas.harness.code_program_limits import refusal_of, takes_model
from atlas.harness.control import CallCancelled, RunControl
from atlas.harness.events import (
    MessageComplete,
    MessageDelta,
    RunEvent,
    Thinking,
    ToolComplete,
    ToolOutputDelta,
    ToolStart,
)
from atlas.harness.who_answers import Answering, noted
from atlas.store import code_program_sessions, code_sessions, plan_limit_waits, tasks
from atlas.store.code_program_sessions import ProgramSession
from atlas.store.code_sessions import CodeSession
from atlas.store.db import transaction
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.sessions import DisplayMetadata, Message, ToolCall, active_history, add_message

type Clock = Callable[[], datetime]

_STDOUT_LIMIT = 4 * 1024 * 1024
_SHUTDOWN_GRACE_S = 2.0
_CANCEL_GRACE_S = 0.5
_MAX_STDERR_LINES = 20

_USER_BIN_DIRS: tuple[str, ...] = (
    "~/.local/bin",
    "~/.bun/bin",
    "~/.cargo/bin",
    "~/.npm-global/bin",
    "/opt/homebrew/bin",
    "/usr/local/bin",
)


def external_session_for(connection: sqlite3.Connection, task: tasks.Task) -> CodeSession | None:
    """Return the `CodeSession` when `task` is a top-level turn bound to an external harness."""
    if task.parent_id is not None or task.subagent_type is not None:
        return None
    session = code_sessions.get(connection, task.session_id)
    if session is None or session.harness == ATLAS:
        return None
    return session


def maybe_stream_turn(
    connection: sqlite3.Connection,
    task: tasks.Task,
    control: RunControl,
    *,
    clock: Clock,
) -> AsyncGenerator[RunEvent] | None:
    """Return an external harness turn stream when `task` targets a non-Atlas Code harness."""
    session = external_session_for(connection, task)
    if session is None:
        return None
    return noted(
        stream_external_turn(connection, session, task, control, clock=clock),
        connection,
        task,
        Answering(_name_of(session.harness), clock().timestamp()),
    )


def _name_of(harness: str) -> str:
    descriptor = config_coding_agents.resolve_code_harness(harness)
    return descriptor.name if descriptor is not None else harness


def build_child_environment(extra_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Build a secret-scrubbed environment from `paths.program_environment()` with `HOME` and
    standard user bin directories prepended to `PATH`."""
    env = paths.program_environment()
    env["HOME"] = str(paths.expand_user_path("~"))
    extra_bins = [str(paths.expand_user_path(folder)) for folder in _USER_BIN_DIRS]
    existing = env.get("PATH", "").split(os.pathsep) if env.get("PATH") else []
    env["PATH"] = os.pathsep.join(dict.fromkeys(part for part in (*extra_bins, *existing) if part))
    if extra_env:
        env.update(extra_env)
    return env


@dataclass
class _ToolSegment:
    lead_text: str = ""
    calls: list[ToolCall] = field(default_factory=list[ToolCall])
    ends: dict[str, ToolEndEvent] = field(default_factory=dict[str, ToolEndEvent])


class _TurnRecorder:
    """Accumulates streamed text and tool steps in chronological order for SQLite persistence."""

    def __init__(self) -> None:
        self._segments: list[_ToolSegment] = []
        self._pending_text: list[str] = []
        self._all_text: list[str] = []
        self._call_segment: dict[str, _ToolSegment] = {}
        self._active_segment: _ToolSegment | None = None

    def add_text(self, chunk: str) -> None:
        if not chunk:
            return
        self._all_text.append(chunk)
        self._pending_text.append(chunk)
        self._active_segment = None

    def add_tool_begin(self, event: ToolBeginEvent) -> None:
        args_json = json.dumps(event.arguments, ensure_ascii=False)
        call = ToolCall(event.call_id, event.name, args_json)
        if self._active_segment is None or self._pending_text:
            lead = "".join(self._pending_text)
            self._pending_text.clear()
            segment = _ToolSegment(lead_text=lead)
            self._segments.append(segment)
            self._active_segment = segment
        self._active_segment.calls.append(call)
        self._call_segment[event.call_id] = self._active_segment

    def add_tool_end(self, event: ToolEndEvent) -> None:
        segment = self._call_segment.get(event.call_id)
        if segment is None:
            segment = _ToolSegment(calls=[ToolCall(event.call_id, event.name, "{}")])
            self._segments.append(segment)
            self._call_segment[event.call_id] = segment
        segment.ends[event.call_id] = event

    @property
    def reply_text(self) -> str:
        return "".join(self._all_text)

    @property
    def has_content(self) -> bool:
        return bool(self._segments or self._all_text)

    def persist(
        self,
        connection: sqlite3.Connection,
        task: tasks.Task,
        *,
        now: float,
        interrupted: bool,
    ) -> None:
        trailing = "".join(self._pending_text)
        if not self._segments and not trailing and not interrupted:
            return
        with transaction(connection):
            if not tasks.same_execution(connection, task):
                return
            for segment in self._segments:
                add_message(
                    connection,
                    task.session_id,
                    Message("assistant", segment.lead_text, tool_calls=tuple(segment.calls)),
                    now=now,
                    task_id=task.id,
                )
                for call in segment.calls:
                    end = segment.ends.get(call.call_id)
                    ok = end.ok if end is not None else False
                    summary = end.summary if end is not None else "Stopped before finishing."
                    output = end.stored_output if end is not None else ""
                    add_message(
                        connection,
                        task.session_id,
                        Message(
                            "tool",
                            output,
                            tool_call_id=call.call_id,
                            tool_name=call.name,
                            display_metadata=DisplayMetadata(ok=ok, summary=summary),
                        ),
                        now=now,
                        task_id=task.id,
                    )
            if trailing or interrupted:
                add_message(
                    connection,
                    task.session_id,
                    Message(
                        "assistant",
                        trailing,
                        display_metadata=DisplayMetadata(interrupted=interrupted),
                    ),
                    now=now,
                    task_id=task.id,
                )


@dataclass
class _PumpContext:
    connection: sqlite3.Connection
    session_id: str
    harness: str
    # The last message the program's own conversation had before this turn; 0 for a new one.
    seen_through: int
    control: RunControl
    clock: Clock
    keep_stdin_open: bool = False
    recorder: _TurnRecorder = field(default_factory=_TurnRecorder)
    non_json: list[str] = field(default_factory=list[str])
    done: TurnDoneEvent | None = None
    interrupted: bool = False


def _prompt_for_turn(connection: sqlite3.Connection, task: tasks.Task) -> str:
    """The user's newest words: a message sent while the turn waited carries it on, so they may not
    be the ones it began with."""
    for stored in reversed(active_history(connection, task.session_id)):
        message = stored.message
        if message.role == "user" and not message.summary and message.content.strip():
            return message.content
    return task.instruction


def _validate_target(session: CodeSession) -> tuple[CodeHarnessDescriptor, Path, Path] | str:
    if session.device_id is not None and session.device_id != ENGINE_MACHINE_ID:
        return (
            "External coding harnesses run locally on this computer right now. "
            "Switch this session to Atlas Code to run on a paired remote device."
        )
    descriptor = config_coding_agents.resolve_code_harness(session.harness)
    if descriptor is None or descriptor.kind == "atlas":
        return f"Unknown external coding harness: {session.harness}."
    binary = config_coding_agents.find_code_harness_binary(descriptor.command)
    if binary is None:
        return (
            f"{descriptor.name} isn't installed on this computer. "
            f"Install `{descriptor.command}` or switch back to Atlas Code."
        )
    workspace = paths.expand_user_path(session.workspace_root)
    if not workspace.is_dir():
        return f"Workspace folder does not exist: {session.workspace_root}."
    return descriptor, binary, workspace


async def _write_json_line(stdin: asyncio.StreamWriter | None, payload: JsonObject) -> None:
    if stdin is None or stdin.is_closing():
        return
    encoded = (json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n").encode(
        "utf-8"
    )
    with suppress(BrokenPipeError, ConnectionResetError, OSError):
        stdin.write(encoded)
        await stdin.drain()


async def _tell(stdin: asyncio.StreamWriter | None, prompt: str) -> None:
    """The whole prompt and nothing after it, as `echo prompt | program` gives it."""
    assert stdin is not None
    with suppress(BrokenPipeError, ConnectionResetError, OSError):
        stdin.write(prompt.encode("utf-8"))
        await stdin.drain()
    _close_stdin(stdin)


def _close_stdin(stdin: asyncio.StreamWriter | None) -> None:
    if stdin is not None and not stdin.is_closing():
        with suppress(OSError):
            stdin.close()


async def _stdout_lines(stdout: asyncio.StreamReader) -> AsyncGenerator[bytes]:
    while True:
        raw = await stdout.readline()
        if not raw:
            return
        yield raw


async def _shutdown_process(
    proc: asyncio.subprocess.Process, family: process_families.Family
) -> None:
    if proc.returncode is not None:
        family.stop()
        return
    family.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=_SHUTDOWN_GRACE_S)
    except TimeoutError:
        family.stop()
        with suppress(OSError):
            await proc.wait()
    else:
        family.stop()


def _translate_event(event: DriverEvent, ctx: _PumpContext, now: float) -> RunEvent | None:
    out: RunEvent | None = None
    match event:
        case SessionCaptured(external_session_id=sid):
            # It has read this turn once it answers (`read_everything`), not once it is asked.
            kept = ProgramSession(ctx.harness, sid, seen_through=ctx.seen_through)
            code_program_sessions.save(ctx.connection, ctx.session_id, kept, now=now)
        case ThoughtEvent(text=text):
            out = Thinking(text, at=now)
        case TextEvent(text=text):
            ctx.recorder.add_text(text)
            out = MessageDelta(text)
        case ToolBeginEvent(call_id=cid, name=name, arguments=args):
            ctx.recorder.add_tool_begin(event)
            out = ToolStart(cid, name, args, at=now)
        case ToolDeltaEvent(call_id=cid, chunk=chunk, stream=stream):
            out = ToolOutputDelta(cid, chunk, stream=stream, at=now)
        case ToolEndEvent(call_id=cid, name=name, ok=ok, summary=summary, detail=detail):
            ctx.recorder.add_tool_end(event)
            out = ToolComplete(cid, name, ok, summary, at=now, detail=detail)
        case TurnDoneEvent():
            ctx.done = event
            if event.fallback_text and not ctx.recorder.reply_text:
                ctx.recorder.add_text(event.fallback_text)
                out = MessageDelta(event.fallback_text)
        case StdinWrite():
            pass
    return out


async def _handle_stdout_line(
    proc: asyncio.subprocess.Process,
    parser: DriverParser,
    ctx: _PumpContext,
    raw: bytes,
) -> list[RunEvent]:
    text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
    if not text:
        return []
    parsed = parser.feed_line(text)
    if parsed is None:
        ctx.non_json.append(text)
        if len(ctx.non_json) > _MAX_STDERR_LINES:
            del ctx.non_json[0]
        return []
    now = ctx.clock().timestamp()
    out: list[RunEvent] = []
    for drv_event in parsed:
        if isinstance(drv_event, StdinWrite):
            await _write_json_line(proc.stdin, drv_event.payload)
        elif (run_event := _translate_event(drv_event, ctx, now)) is not None:
            out.append(run_event)
    return out


async def _pump_stdout(
    proc: asyncio.subprocess.Process,
    parser: DriverParser,
    ctx: _PumpContext,
) -> AsyncGenerator[RunEvent]:
    assert proc.stdout is not None
    try:
        async with aclosing(ctx.control.model_call(_stdout_lines(proc.stdout))) as lines:
            async for raw in lines:
                for run_event in await _handle_stdout_line(proc, parser, ctx, raw):
                    yield run_event
                if ctx.done is not None and ctx.keep_stdin_open:
                    _close_stdin(proc.stdin)
                    return
    except CallCancelled:
        ctx.interrupted = True
        cancel_msgs = parser.cancel_messages()
        for msg in cancel_msgs:
            await _write_json_line(proc.stdin, msg)
        _close_stdin(proc.stdin)
        if cancel_msgs and proc.returncode is None:
            with suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), timeout=_CANCEL_GRACE_S)


_MOST_SAID = 200
_REFUSED = {
    "limit": "{name} has reached its plan's usage limit for now. Carry on with another coding"
    " agent, or send this again once it resets.",
    "signed_out": "Nobody is signed in to {name} on this computer. Run `{command}` in a terminal"
    " and sign in, then send this again.",
}


def _final_event(
    descriptor: CodeHarnessDescriptor,
    ctx: _PumpContext,
    returncode: int | None,
) -> MessageComplete:
    reply = ctx.recorder.reply_text
    if (
        ctx.interrupted
        or ctx.control.stop_requested
        or (ctx.done is not None and ctx.done.cancelled)
    ):
        return MessageComplete("interrupted", reply)
    tail = "\n".join(ctx.non_json[-5:]).strip()
    if ctx.done is not None and ctx.done.error:
        msg, refusal = ctx.done.error, ctx.done.refusal
    elif ctx.done is None and returncode not in (0, None):
        msg = tail or f"{descriptor.name} exited with code {returncode}."
        refusal = refusal_of(msg)
    else:
        return MessageComplete("complete", reply)
    if refusal in _REFUSED:
        words = _REFUSED[refusal].format(name=descriptor.name, command=descriptor.command)
        said = " ".join(msg.split())[:_MOST_SAID]
        words = f"{words} {descriptor.name} said: {said}"
        reason = "model_busy" if refusal == "limit" else "other"
        return MessageComplete("error", reply, error=words, reason=reason)
    return MessageComplete("error", reply, error=msg)


def _at_its_limit(ctx: _PumpContext) -> bool:
    if ctx.done is not None and ctx.done.error:
        return ctx.done.refusal == "limit"
    return ctx.done is None and refusal_of("\n".join(ctx.non_json[-5:])) == "limit"


# The plan each program works on, where Atlas can ask it when it resets.
_PLAN: dict[str, plan_usage.PlanName] = {
    "claude_code": "claude",
    "codex": "chatgpt",
    "antigravity": "gemini",
}


async def _limited(
    connection: sqlite3.Connection,
    session: CodeSession,
    task: tasks.Task,
    ctx: _PumpContext,
    final: MessageComplete,
) -> MessageComplete:
    """How a turn at its program's limit ends: it waits for the plan to reset, or for the user to
    say. Stop still stops it while the plan is asked when that is."""
    if final.status != "error":
        return final
    resets_at = ctx.done.resets_at if ctx.done is not None else None
    if resets_at is None and (plan := _PLAN.get(session.harness)) is not None:
        resets_at = await plan_usage.used_up_until(plan, now=lambda: ctx.clock().timestamp())
    if ctx.control.stop_requested:
        return MessageComplete("interrupted", final.text)
    now = ctx.clock().timestamp()
    met = PlanLimit(_name_of(session.harness), final.error or "", resets_at)
    bound = code_sessions.get(connection, session.session_id)
    if bound is not None and _runs_on(bound) != _runs_on(session):
        # The user gave it another program or model meanwhile: it goes on there within a minute.
        met = PlanLimit(met.plan, met.said, None)
        waiting = plan_limit_waits.wait(connection, task, met, now=now, goes_on="at_once")
    else:
        waiting = plan_limit.chat_waits(connection, task, met, now=now)
    return MessageComplete("yielded", "", retry_after=now) if waiting else final


def _runs_on(session: CodeSession) -> tuple[str, str | None]:
    return session.harness, session.model_override


def _lost_its_conversation(ctx: _PumpContext) -> bool:
    """The program no longer has the conversation it was asked to resume, and did nothing."""
    if ctx.recorder.has_content:
        return False
    if ctx.done is not None and ctx.done.refusal == "lost":
        return True
    return any(refusal_of(line) == "lost" for line in ctx.non_json)


@dataclass(frozen=True)
class _Program:
    """The program this turn runs, where it is, the folder it works in and where the whole record of
    the chat is kept for it."""

    descriptor: CodeHarnessDescriptor
    binary: Path
    workspace: Path
    whole: code_handover.WholeRecord


def _launch_config(
    connection: sqlite3.Connection,
    session: CodeSession,
    task: tasks.Task,
    program: _Program,
    kept: ProgramSession | None,
) -> TurnLaunchConfig:
    """The turn as the program is started on it: its own conversation resumed when it has one, and
    what it missed told before what the user asks."""
    model = session.model_override
    prompt = code_handover.prompt(
        active_history(connection, session.session_id),
        _prompt_for_turn(connection, task),
        seen_through=kept.seen_through if kept is not None else 0,
        whole=program.whole,
    )
    whole = program.whole
    return TurnLaunchConfig(
        descriptor=program.descriptor,
        binary=str(program.binary),
        prompt=prompt,
        readable=str(whole.folder) if whole.kept else None,
        workspace_root=str(program.workspace),
        approval_mode=session.approval_mode,
        model_override=model if model and takes_model(session.harness, model) else None,
        external_session_id=kept.program_session_id if kept is not None else None,
    )


async def _run_program(
    program: _Program, cfg: TurnLaunchConfig, ctx: _PumpContext
) -> AsyncGenerator[RunEvent]:
    """Start the program on the turn and stream what it does into `ctx`; ends with one
    MessageComplete."""
    spec, parser = build_driver(cfg)
    ctx.keep_stdin_open = spec.keep_stdin_open
    options = process_families.SpawnOptions(
        stdin=asyncio.subprocess.PIPE
        if spec.keep_stdin_open or spec.told is not None
        else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        limit=_STDOUT_LIMIT,
    )
    try:
        proc, family = await process_families.start_async(
            spec.argv,
            cwd=program.workspace,
            env=build_child_environment(spec.extra_env),
            options=options,
        )
    except OSError as exc:
        name = program.descriptor.name
        yield MessageComplete("error", "", error=f"Could not start {name}: {exc}")
        return
    try:
        for initial in spec.initial_stdin:
            await _write_json_line(proc.stdin, initial)
        if spec.told is not None:
            await _tell(proc.stdin, spec.told)
        async for event in _pump_stdout(proc, parser, ctx):
            yield event
        if not ctx.interrupted and proc.returncode is None:
            with suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), timeout=_SHUTDOWN_GRACE_S)
    finally:
        _close_stdin(proc.stdin)
        await _shutdown_process(proc, family)
    yield _final_event(program.descriptor, ctx, proc.returncode)


async def stream_external_turn(
    connection: sqlite3.Connection,
    session: CodeSession,
    task: tasks.Task,
    control: RunControl,
    *,
    clock: Clock,
) -> AsyncGenerator[RunEvent]:
    """Run one turn on an external CLI harness and stream normalized Atlas Code `RunEvent`s. A
    program that no longer has its conversation is started afresh, once, on Atlas's record."""
    try:
        validated = _validate_target(session)
        if isinstance(validated, str):
            yield MessageComplete("error", "", error=validated)
            return
        code_run.turn_settings(connection, task, "auto")
        with code_handover.whole_record() as whole:
            program = _Program(*validated, whole)
            while True:
                kept = code_program_sessions.get(connection, session.session_id, session.harness)
                seen = kept.seen_through if kept is not None else 0
                cfg = _launch_config(connection, session, task, program, kept)
                ctx = _PumpContext(
                    connection, session.session_id, session.harness, seen, control, clock
                )
                final = MessageComplete("error", "")
                async for event in _run_program(program, cfg, ctx):
                    if isinstance(event, MessageComplete):
                        final = event
                    else:
                        yield event
                if cfg.external_session_id is None or not _lost_its_conversation(ctx):
                    break
                code_program_sessions.forget(connection, session.session_id, session.harness)
        if final.status in {"complete", "interrupted"} or ctx.recorder.has_content:
            now = clock().timestamp()
            ctx.recorder.persist(
                connection, task, now=now, interrupted=final.status == "interrupted"
            )
            if final.status == "complete" or ctx.recorder.has_content:
                code_program_sessions.read_everything(
                    connection, session.session_id, session.harness, now=now
                )
        if _at_its_limit(ctx):
            final = await _limited(connection, session, task, ctx, final)
        yield final
    finally:
        control.end()
