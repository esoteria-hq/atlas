"""Async subprocess runner for external Atlas Code harnesses (`claude_code`, `codex`, `pi`, and
`acp:*`): scrubbed child environment, `process_families.Family` lifecycle, `RunControl` stop
handling, turn checkpoints, resuming the program's own conversation (`store.code_program_sessions`)
or telling it what it missed (`code_handover`), SQLite message persistence, interactive ACP approval
bridging, and remote execution over WS `/device` (`code_external_remote`)."""

from __future__ import annotations

import asyncio
import getpass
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
from atlas.harness import code_external_drivers as drv
from atlas.harness import code_external_remote as ext_remote
from atlas.harness import code_external_review as ext_review
from atlas.harness import code_handover, code_run, events, plan_limit, plan_usage
from atlas.harness.code_external_acp import AcpMcpServer, PermissionRequestEvent
from atlas.harness.code_external_drivers import DriverEvent, DriverParser, TurnLaunchConfig
from atlas.harness.code_external_remote import (
    DEFAULT_APPROVAL_TIMEOUT_S as DEFAULT_APPROVAL_TIMEOUT_S,
)
from atlas.harness.code_external_remote import (
    ExternalTurnDeps,
    JsonWriter,
    TurnRecorder,
    close_stdin,
    shutdown_process,
    tell_stdin,
    write_json_line,
)
from atlas.harness.code_program_json import JsonObject
from atlas.harness.code_program_limits import refusal_of, takes_model
from atlas.harness.control import CallCancelled, RunControl
from atlas.harness.events import MessageComplete, RunEvent
from atlas.harness.who_answers import Answering, noted
from atlas.store import code_program_sessions, code_sessions, plan_limit_waits, tasks
from atlas.store.code_program_sessions import ProgramSession
from atlas.store.code_sessions import CodeSession
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.sessions import active_history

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
    deps: ExternalTurnDeps | None = None,
) -> AsyncGenerator[RunEvent] | None:
    """Return an external harness turn stream when `task` targets a non-Atlas Code harness."""
    session = external_session_for(connection, task)
    if session is None:
        return None
    req = _TurnRequest(connection, session, task, control, clock, deps or ExternalTurnDeps())
    return noted(
        _stream_turn(req),
        connection,
        task,
        Answering(_name_of(session.harness), clock().timestamp()),
    )


def _name_of(harness: str) -> str:
    descriptor = config_coding_agents.resolve_code_harness(harness)
    return descriptor.name if descriptor is not None else harness


_IDENTITY_ENV = ("USER", "LOGNAME", "SHELL", "SSH_AUTH_SOCK")
_XDG_ENV = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME")


def build_child_environment(extra_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Secret-scrubbed child env with `HOME`, user identity/XDG vars (for Keychain), and `PATH`."""
    env = {
        **paths.program_environment(),
        **{k: v for k in (*_IDENTITY_ENV, *_XDG_ENV) if (v := os.environ.get(k))},
        "HOME": str(paths.expand_user_path("~")),
    }
    if "USER" not in env or "LOGNAME" not in env:
        with suppress(OSError, KeyError):
            if user := getpass.getuser():
                env.setdefault("USER", user)
                env.setdefault("LOGNAME", user)
    extra_bins = [str(paths.expand_user_path(folder)) for folder in _USER_BIN_DIRS]
    existing = env.get("PATH", "").split(os.pathsep) if env.get("PATH") else []
    env["PATH"] = os.pathsep.join(dict.fromkeys(part for part in (*extra_bins, *existing) if part))
    if extra_env:
        env.update(extra_env)
    return env


@dataclass
class _PumpContext:
    connection: sqlite3.Connection
    session_id: str
    task_id: str
    harness: str
    harness_name: str
    device_id: str | None
    # The last message the program's own conversation had before this turn; 0 for a new one.
    seen_through: int
    control: RunControl
    clock: Clock
    deps: ExternalTurnDeps = field(default_factory=ExternalTurnDeps)
    keep_stdin_open: bool = False
    recorder: TurnRecorder = field(default_factory=TurnRecorder)
    non_json: list[str] = field(default_factory=list[str])
    done: drv.TurnDoneEvent | None = None
    interrupted: bool = False
    steered: bool = False
    awaiting_steer_cancel: bool = False
    pending_followup: str | None = None
    steer_events: list[RunEvent] = field(default_factory=list[RunEvent])
    on_steer: ext_remote.SteerHandler | None = None

    def approval_target(self) -> ext_remote.ApprovalTarget:
        return ext_remote.ApprovalTarget(
            self.connection,
            self.session_id,
            self.task_id,
            self.harness_name,
            self.device_id,
            self.control,
            lambda: self.clock().timestamp(),
            self.deps.card_desk,
            self.deps.approval_timeout_s,
        )


def _prompt_for_turn(connection: sqlite3.Connection, task: tasks.Task) -> str:
    """The user's newest words: a message sent while the turn waited carries it on, so they may not
    be the ones it began with."""
    for stored in reversed(active_history(connection, task.session_id)):
        message = stored.message
        if message.role == "user" and not message.summary and message.content.strip():
            return message.content
    return task.instruction


def _is_remote(session: CodeSession) -> bool:
    return session.device_id is not None and session.device_id != ENGINE_MACHINE_ID


def _resolve_descriptor(session: CodeSession) -> CodeHarnessDescriptor | str:
    descriptor = config_coding_agents.resolve_code_harness(session.harness)
    if descriptor is None or descriptor.kind == "atlas":
        return f"Unknown external coding harness: {session.harness}."
    return descriptor


def _validate_target(session: CodeSession) -> tuple[CodeHarnessDescriptor, Path, Path] | str:
    descriptor = _resolve_descriptor(session)
    if isinstance(descriptor, str):
        return descriptor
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


def _translate_event(event: DriverEvent, ctx: _PumpContext, now: float) -> RunEvent | None:
    out: RunEvent | None = None
    match event:
        case drv.SessionCaptured(external_session_id=sid):
            # It has read this turn once it answers (`read_everything`), not once it is asked.
            kept = ProgramSession(ctx.harness, sid, seen_through=ctx.seen_through)
            code_program_sessions.save(ctx.connection, ctx.session_id, kept, now=now)
        case drv.ThoughtEvent(text=text):
            out = events.Thinking(text, at=now)
        case drv.TextEvent(text=text):
            ctx.recorder.add_text(text)
            out = events.MessageDelta(text)
        case drv.ToolBeginEvent(call_id=cid, name=name, arguments=args):
            ctx.recorder.add_tool_begin(event)
            out = events.ToolStart(cid, name, args, at=now)
        case drv.ToolDeltaEvent(call_id=cid, chunk=chunk, stream=stream):
            out = events.ToolOutputDelta(cid, chunk, stream=stream, at=now)
        case drv.ToolEndEvent(call_id=cid, name=name, ok=ok, summary=summary, detail=detail):
            ctx.recorder.add_tool_end(event)
            out = events.ToolComplete(cid, name, ok, summary, at=now, detail=detail)
        case drv.TurnDoneEvent():
            ctx.done = event
            if event.fallback_text and not ctx.recorder.reply_text:
                ctx.recorder.add_text(event.fallback_text)
                out = events.MessageDelta(event.fallback_text)
        case drv.StdinWrite() | PermissionRequestEvent():
            pass
    return out


async def _handle_decoded_line(
    write_json: JsonWriter,
    parser: DriverParser,
    ctx: _PumpContext,
    text: str,
) -> list[RunEvent]:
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
        if isinstance(drv_event, drv.StdinWrite):
            await write_json(drv_event.payload)
        elif isinstance(drv_event, PermissionRequestEvent):
            await ext_remote.answer_acp_permission(write_json, ctx.approval_target(), drv_event)
        elif (run_event := _translate_event(drv_event, ctx, now)) is not None:
            out.append(run_event)
    return out


async def _stdout_ticks(
    stdout: asyncio.StreamReader, *, poll_steer: bool
) -> AsyncGenerator[bytes | None]:
    """Yield lines from `stdout`, plus `None` ticks when polling for mid-turn steering."""
    timeout = ext_remote.STEER_POLL_SLICE_S if poll_steer else None
    while True:
        try:
            raw = await asyncio.wait_for(stdout.readline(), timeout=timeout)
        except TimeoutError:
            yield None
            continue
        if not raw:
            return
        yield raw


async def _maybe_send_steer_cancel(
    write: JsonWriter, parser: DriverParser, ctx: _PumpContext, deadline: float | None
) -> float | None:
    if ctx.awaiting_steer_cancel or not parser.can_steer() or not ctx.control.has_corrections:
        return deadline
    ctx.awaiting_steer_cancel = True
    ctx.steered = True
    for msg in parser.cancel_messages():
        await write(msg)
    now_t = asyncio.get_running_loop().time()  # real clock: a timeout
    return now_t + ext_remote.STEER_CANCEL_GRACE_S


def _steer_timed_out(ctx: _PumpContext, deadline: float | None) -> bool:
    if not ctx.awaiting_steer_cancel or deadline is None:
        return False
    return asyncio.get_running_loop().time() >= deadline  # real clock: a timeout


async def _handle_pump_cancel(
    proc: asyncio.subprocess.Process, parser: DriverParser, ctx: _PumpContext
) -> None:
    ctx.interrupted = True
    cancel_msgs = parser.cancel_messages()
    for msg in cancel_msgs:
        await write_json_line(proc.stdin, msg)
    close_stdin(proc.stdin)
    if cancel_msgs and proc.returncode is None:
        with suppress(TimeoutError):
            await asyncio.wait_for(proc.wait(), timeout=_CANCEL_GRACE_S)


async def _process_pump_line(
    write: JsonWriter, parser: DriverParser, ctx: _PumpContext, raw: bytes
) -> tuple[list[RunEvent], bool, bool]:
    """Process one stdout line; returns `(events, continued_steer, should_stop)`."""
    text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
    out = await _handle_decoded_line(write, parser, ctx, text)
    if ctx.done is None:
        return out, False, False
    continued = await _continue_after_done(write, parser, ctx)
    out.extend(ctx.steer_events)
    ctx.steer_events.clear()
    if continued:
        return out, True, False
    return out, False, ctx.keep_stdin_open


async def _pump_stdout(
    proc: asyncio.subprocess.Process,
    parser: DriverParser,
    ctx: _PumpContext,
) -> AsyncGenerator[RunEvent]:
    assert proc.stdout is not None

    async def _write(payload: JsonObject) -> None:
        await write_json_line(proc.stdin, payload)

    deadline: float | None = None
    ticks = _stdout_ticks(proc.stdout, poll_steer=ctx.keep_stdin_open)
    try:
        async with aclosing(ctx.control.model_call(ticks)) as stream:
            async for raw in stream:
                deadline = await _maybe_send_steer_cancel(_write, parser, ctx, deadline)
                if raw is None:
                    if _steer_timed_out(ctx, deadline):
                        close_stdin(proc.stdin)
                        return
                    continue
                emitted, continued, stop_now = await _process_pump_line(_write, parser, ctx, raw)
                for ev in emitted:
                    yield ev
                if continued:
                    deadline = None
                elif stop_now:
                    close_stdin(proc.stdin)
                    return
    except CallCancelled:
        await _handle_pump_cancel(proc, parser, ctx)


async def _continue_after_done(write: JsonWriter, parser: DriverParser, ctx: _PumpContext) -> bool:
    wants_steer = (
        ctx.awaiting_steer_cancel
        or (ctx.keep_stdin_open and parser.can_steer() and ctx.control.has_corrections)
    ) and not ctx.control.stop_requested
    if not wants_steer or ctx.on_steer is None:
        return False
    steer_events, continued = await ctx.on_steer(parser, write)
    ctx.steer_events.extend(steer_events)
    return continued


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
class _TurnRequest:
    connection: sqlite3.Connection
    session: CodeSession
    task: tasks.Task
    control: RunControl
    clock: Clock
    deps: ExternalTurnDeps


@dataclass(frozen=True)
class _LaunchTarget:
    descriptor: CodeHarnessDescriptor
    binary: str
    workspace_root: str
    whole: code_handover.WholeRecord | None = None


def _build_launch_config(
    req: _TurnRequest,
    target: _LaunchTarget,
    kept: ProgramSession | None,
    mcp_servers: tuple[AcpMcpServer, ...],
    *,
    prompt_override: str | None = None,
) -> TurnLaunchConfig:
    model = req.session.model_override
    if prompt_override is not None and kept is not None:
        prompt = prompt_override
    else:
        prompt = code_handover.prompt(
            active_history(req.connection, req.session.session_id),
            prompt_override or _prompt_for_turn(req.connection, req.task),
            seen_through=kept.seen_through if kept is not None else 0,
            whole=target.whole,
        )
    return TurnLaunchConfig(
        descriptor=target.descriptor,
        binary=target.binary,
        prompt=prompt,
        readable=str(target.whole.folder)
        if target.whole is not None and target.whole.kept
        else None,
        workspace_root=target.workspace_root,
        approval_mode=req.session.approval_mode,
        model_override=model if model and takes_model(req.session.harness, model) else None,
        external_session_id=kept.program_session_id if kept is not None else None,
        mcp_servers=mcp_servers,
    )


async def _run_program(
    target: _LaunchTarget, cfg: TurnLaunchConfig, ctx: _PumpContext
) -> AsyncGenerator[RunEvent]:
    """Stream the program's turn into `ctx`, unless it was stopped; ends with a MessageComplete."""
    spec, parser = drv.build_driver(cfg)
    ctx.keep_stdin_open = spec.keep_stdin_open
    if ctx.control.stop_requested:
        yield _final_event(target.descriptor, ctx, None)
        return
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
            cwd=Path(target.workspace_root),
            env=build_child_environment(spec.extra_env),
            options=options,
        )
    except OSError as exc:
        yield MessageComplete("error", "", error=f"Could not start {target.descriptor.name}: {exc}")
        return
    try:
        for initial in spec.initial_stdin:
            await write_json_line(proc.stdin, initial)
        if spec.told is not None:
            await tell_stdin(proc.stdin, spec.told)
        async for event in _pump_stdout(proc, parser, ctx):
            yield event
        if not ctx.interrupted and proc.returncode is None:
            with suppress(TimeoutError):
                await asyncio.wait_for(proc.wait(), timeout=_SHUTDOWN_GRACE_S)
    finally:
        close_stdin(proc.stdin)
        await shutdown_process(proc, family, grace_s=_SHUTDOWN_GRACE_S)
    yield _final_event(target.descriptor, ctx, proc.returncode)


async def _run_remote_attempt(
    req: _TurnRequest,
    descriptor: CodeHarnessDescriptor,
    cfg: TurnLaunchConfig,
    ctx: _PumpContext,
) -> AsyncGenerator[RunEvent]:
    assert req.deps.devices is not None and req.session.device_id is not None
    state = ext_remote.RemoteRunState(reply_text=lambda: ctx.recorder.reply_text)

    async def _on_line(writer: JsonWriter, parser: DriverParser, text: str) -> list[RunEvent]:
        events_out = await _handle_decoded_line(writer, parser, ctx, text)
        state.done = ctx.done is not None
        return events_out

    def _finish(desc: CodeHarnessDescriptor, code: int | None) -> MessageComplete:
        ctx.interrupted = ctx.interrupted or state.interrupted
        ctx.steered = ctx.steered or state.steered
        return _final_event(desc, ctx, code)

    async def _on_remote_steer(
        parser: DriverParser, writer: JsonWriter
    ) -> tuple[list[RunEvent], bool]:
        ctx.awaiting_steer_cancel = ctx.awaiting_steer_cancel or state.awaiting_steer_cancel
        ctx.steered = ctx.steered or state.steered
        assert ctx.on_steer is not None
        return await ctx.on_steer(parser, writer)

    remote_req = ext_remote.RemoteRunRequest(
        descriptor=descriptor,
        device_id=req.session.device_id,
        devices=req.deps.devices,
        cfg=cfg,
        control=ctx.control,
        state=state,
        handle_line=_on_line,
        build_final=_finish,
        on_steer=_on_remote_steer if ctx.on_steer is not None else None,
    )
    async for event in ext_remote.run_remote_program(remote_req):
        yield event


async def _finish_turn(
    req: _TurnRequest, ctx: _PumpContext, final: MessageComplete
) -> MessageComplete:
    if final.status in {"complete", "interrupted"} or ctx.recorder.has_content:
        now = ctx.clock().timestamp()
        ctx.recorder.persist(
            req.connection, req.task, now=now, interrupted=final.status == "interrupted"
        )
        if final.status == "complete" or ctx.recorder.has_content:
            code_program_sessions.read_everything(
                req.connection, req.session.session_id, req.session.harness, now=now
            )
    if _at_its_limit(ctx):
        return await _limited(req.connection, req.session, req.task, ctx, final)
    return final


def _persist_segment(req: _TurnRequest, ctx: _PumpContext, *, interrupted: bool) -> None:
    if not ctx.recorder.has_content and not interrupted:
        return
    now = ctx.clock().timestamp()
    ctx.recorder.persist(req.connection, req.task, now=now, interrupted=interrupted)
    if ctx.recorder.has_content:
        code_program_sessions.read_everything(
            req.connection, req.session.session_id, req.session.harness, now=now
        )


def _make_steer_handler(req: _TurnRequest, ctx: _PumpContext) -> ext_remote.SteerHandler:
    async def _on_steer(parser: DriverParser, writer: JsonWriter) -> tuple[list[RunEvent], bool]:
        if ctx.recorder.has_content:
            was_cancelled = ctx.awaiting_steer_cancel or bool(ctx.done and ctx.done.cancelled)
            _persist_segment(req, ctx, interrupted=was_cancelled)
            ctx.recorder = TurnRecorder()
        taken, prompt = await ext_remote.drain_external_corrections(
            req.connection,
            req.session.session_id,
            req.task.id,
            req.control,
            now=req.clock(),
        )
        if not taken:
            return [], False
        followups = parser.followup_messages(prompt)
        if not followups:
            ctx.pending_followup = prompt
            return list(taken), False
        ctx.done = None
        ctx.awaiting_steer_cancel = False
        ctx.steered = False
        for msg in followups:
            await writer(msg)
        return list(taken), True

    return _on_steer


def _new_ctx(req: _TurnRequest, harness_name: str, seen: int) -> _PumpContext:
    ctx = _PumpContext(
        req.connection,
        req.session.session_id,
        req.task.id,
        req.session.harness,
        harness_name,
        req.session.device_id,
        seen,
        req.control,
        req.clock,
        deps=req.deps,
    )
    ctx.on_steer = _make_steer_handler(req, ctx)
    return ctx


async def _take_followup(
    req: _TurnRequest, ctx: _PumpContext, final: MessageComplete
) -> tuple[list[RunEvent], str | None]:
    has_waiting = ctx.pending_followup is not None or (
        req.control.has_corrections and (final.status in {"complete", "interrupted"} or ctx.steered)
    )
    if req.control.stop_requested or not has_waiting:
        return [], None
    if ctx.recorder.has_content:
        _persist_segment(req, ctx, interrupted=ctx.steered)
    if ctx.pending_followup is not None:
        return [], ctx.pending_followup
    taken, prompt = await ext_remote.drain_external_corrections(
        req.connection, req.session.session_id, req.task.id, req.control, now=req.clock()
    )
    return list(taken), prompt or None


async def _run_with_resume(
    req: _TurnRequest,
    target: _LaunchTarget,
    mcp_servers: tuple[AcpMcpServer, ...],
    attempt: Callable[[TurnLaunchConfig, _PumpContext], AsyncGenerator[RunEvent]],
) -> AsyncGenerator[RunEvent]:
    prompt_override: str | None = None
    while True:
        kept = code_program_sessions.get(
            req.connection, req.session.session_id, req.session.harness
        )
        seen = kept.seen_through if kept is not None else 0
        cfg = _build_launch_config(req, target, kept, mcp_servers, prompt_override=prompt_override)
        ctx = _new_ctx(req, target.descriptor.name, seen)
        final = MessageComplete("error", "")
        async for ev in attempt(cfg, ctx):
            if isinstance(ev, MessageComplete):
                final = ev
            else:
                yield ev
        if cfg.external_session_id is not None and _lost_its_conversation(ctx):
            code_program_sessions.forget(
                req.connection, req.session.session_id, req.session.harness
            )
            continue
        taken_events, next_prompt = await _take_followup(req, ctx, final)
        for ev in taken_events:
            yield ev
        if next_prompt is not None:
            prompt_override = next_prompt
            continue
        break
    settled = await _finish_turn(req, ctx, final)
    if settled.status == "complete" and not req.control.stop_requested:
        rev_target = ext_review.AdvisorReviewTarget(
            req.connection,
            req.session,
            req.task,
            req.control,
            req.deps,
            target.descriptor.name,
            lambda: req.clock().timestamp(),
        )
        review_events, review_text = await ext_review.run_external_advisor_review(rev_target)
        for ev in review_events:
            yield ev
        if review_text:
            settled = MessageComplete("complete", settled.text + review_text)
    yield settled


async def _stream_remote_turns(req: _TurnRequest) -> AsyncGenerator[RunEvent]:
    descriptor = _resolve_descriptor(req.session)
    if isinstance(descriptor, str):
        yield MessageComplete("error", "", error=descriptor)
        return
    if req.deps.devices is None or req.session.device_id is None:
        yield MessageComplete(
            "error", "", error="No remote device connection is available for this session."
        )
        return
    await code_run.capture_remote_turn_checkpoint(req.connection, req.deps.devices, req.task)
    mcp_servers = (
        await ext_remote.load_acp_mcp_servers(
            req.connection, deps=req.deps, now=req.clock().timestamp(), include_stdio=False
        )
        if descriptor.kind == "acp"
        else ()
    )
    target = _LaunchTarget(descriptor, descriptor.command, req.session.workspace_root)
    async for ev in _run_with_resume(
        req, target, mcp_servers, lambda cfg, ctx: _run_remote_attempt(req, descriptor, cfg, ctx)
    ):
        yield ev


async def _stream_local_turns(req: _TurnRequest) -> AsyncGenerator[RunEvent]:
    validated = _validate_target(req.session)
    if isinstance(validated, str):
        yield MessageComplete("error", "", error=validated)
        return
    await code_run.capture_local_turn_checkpoint(req.connection, req.task)
    mcp_servers = (
        await ext_remote.load_acp_mcp_servers(
            req.connection, deps=req.deps, now=req.clock().timestamp(), include_stdio=True
        )
        if validated[0].kind == "acp"
        else ()
    )
    with code_handover.whole_record() as whole:
        descriptor, binary, workspace = validated
        target = _LaunchTarget(descriptor, str(binary), str(workspace), whole)
        async for ev in _run_with_resume(
            req, target, mcp_servers, lambda cfg, ctx: _run_program(target, cfg, ctx)
        ):
            yield ev


async def _stream_turn(req: _TurnRequest) -> AsyncGenerator[RunEvent]:
    try:
        runner = _stream_remote_turns if _is_remote(req.session) else _stream_local_turns
        async for event in runner(req):
            yield event
    finally:
        req.control.end()


async def stream_external_turn(
    connection: sqlite3.Connection,
    session: CodeSession,
    task: tasks.Task,
    control: RunControl,
    *,
    clock: Clock,
) -> AsyncGenerator[RunEvent]:
    """Run one turn on an external CLI harness (locally or on a paired remote `atlas node`)."""
    req = _TurnRequest(connection, session, task, control, clock, ExternalTurnDeps())
    async for event in _stream_turn(req):
        yield event
