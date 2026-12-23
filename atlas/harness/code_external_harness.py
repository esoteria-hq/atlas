"""Async subprocess runner for external Atlas Code harnesses (`claude_code`, `codex`, `pi`, and
`acp:*`): scrubbed child environment, `process_families.Family` lifecycle, `RunControl` stop
handling, turn checkpoints, resuming the program's own conversation (`store.code_program_sessions`)
or telling it what it missed (`code_handover`), and SQLite message persistence."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from collections.abc import AsyncGenerator, Awaitable, Callable, Mapping
from contextlib import aclosing, suppress
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol, cast

from atlas import config_coding_agents, paths, process_families
from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.coding_agent_kinds import ATLAS
from atlas.config_coding_agents import CodeHarnessDescriptor
from atlas.connections import custom_mcp as custom_mcp_conn
from atlas.devices.devices import NotAnswered, Refused
from atlas.files_computer import ENGINE_MACHINE_ID
from atlas.harness import code_handover, code_run, plan_limit, plan_usage
from atlas.harness.code_external_drivers import (
    AcpMcpServer,
    AcpPermissionDecision,
    DriverEvent,
    DriverParser,
    PermissionRequestEvent,
    SessionCaptured,
    StdinWrite,
    TextEvent,
    ThoughtEvent,
    ToolBeginEvent,
    ToolDeltaEvent,
    ToolEndEvent,
    TurnDoneEvent,
    TurnLaunchConfig,
    acp_permission_response,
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
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import CredentialsShut, load_tokens
from atlas.store import (
    approvals,
    auto_review_blocks,
    code_program_sessions,
    code_sessions,
    custom_mcp,
    plan_limit_waits,
    tasks,
)
from atlas.store.auto_review_blocks import RETRIED_IN_ITS_RUN_KEY
from atlas.store.code_program_sessions import ProgramSession
from atlas.store.code_sessions import CodeSession
from atlas.store.db import subscribe, transaction
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.sessions import DisplayMetadata, Message, ToolCall, active_history, add_message
from atlas.tools.registry import CardDesk, DeviceLine, ProviderAccess

type Clock = Callable[[], datetime]

logger = logging.getLogger(__name__)

_STDOUT_LIMIT = 4 * 1024 * 1024
_SHUTDOWN_GRACE_S = 2.0
_CANCEL_GRACE_S = 0.5
_MAX_STDERR_LINES = 20
_REMOTE_START_TIMEOUT_S = 30.0
_REMOTE_POLL_WAIT_S = 15.0
_REMOTE_POLL_RPC_TIMEOUT_S = 25.0
_REMOTE_STDIN_TIMEOUT_S = 15.0
_REMOTE_STOP_TIMEOUT_S = 10.0
DEFAULT_APPROVAL_TIMEOUT_S = 300.0
_APPROVAL_POLL_INTERVAL_S = 0.25

type _JsonWriter = Callable[[JsonObject], Awaitable[None]]


class _CardPublisher(Protocol):
    def request_card(self, card_id: str) -> None: ...
    def publish_card(self, card_id: str) -> None: ...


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
    devices: DeviceLine | None = None,
    card_desk: CardDesk | None = None,
    providers: ProviderAccess | None = None,
) -> AsyncGenerator[RunEvent] | None:
    """Return an external harness turn stream when `task` targets a non-Atlas Code harness."""
    session = external_session_for(connection, task)
    if session is None:
        return None
    return noted(
        stream_external_turn(
            connection,
            session,
            task,
            control,
            clock=clock,
            devices=devices,
            card_desk=card_desk,
            providers=providers,
        ),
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
    task_id: str
    harness: str
    harness_name: str
    device_id: str | None
    # The last message the program's own conversation had before this turn; 0 for a new one.
    seen_through: int
    control: RunControl
    clock: Clock
    card_desk: CardDesk | None = None
    approval_timeout_s: float = DEFAULT_APPROVAL_TIMEOUT_S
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
        case StdinWrite() | PermissionRequestEvent():
            pass
    return out


def _card_publisher(card_desk: CardDesk | None) -> _CardPublisher | None:
    if card_desk is None:
        return None
    if callable(getattr(card_desk, "request_card", None)) and callable(
        getattr(card_desk, "publish_card", None)
    ):
        return cast(_CardPublisher, card_desk)
    return None


def _dismiss_pending_acp_card(
    ctx: _PumpContext, card_id: str, *, problem: str | None = None
) -> None:
    now = ctx.clock().timestamp()
    current = approvals.find_card(ctx.connection, card_id)
    if current is not None and current.status == "pending":
        approvals.dismiss(ctx.connection, card_id, now=now, by=None, problem=problem)
    approvals.heard(ctx.connection, card_id, now=now)
    if (pub := _card_publisher(ctx.card_desk)) is not None:
        pub.publish_card(card_id)


async def _resolve_acp_permission(
    ctx: _PumpContext, event: PermissionRequestEvent
) -> AcpPermissionDecision:
    if code_sessions.has_session_allow(ctx.connection, ctx.session_id, "tool", event.tool_name):
        return "allow_always"
    now = ctx.clock().timestamp()
    offers_always = any(opt.kind == "allow_always" for opt in event.options)
    rule_text = f"Allow {ctx.harness_name} to run {event.title}" if offers_always else None
    reason = f"{ctx.harness_name} requested permission to run {event.title}."
    block = auto_review_blocks.record(
        ctx.connection,
        session_id=ctx.session_id,
        task_id=ctx.task_id,
        tool=event.tool_name,
        arguments=event.arguments,
        account=ctx.harness_name,
        effect=event.tool_kind or "action",
        site=None,
        reason=reason,
        proposed_allow_rule=rule_text,
        verdict={"decision": "ACP_PERMISSION", "reason": reason},
        review_failed=False,
        review_id="",
        run_id=None,
        now=now,
    )
    card = approvals.create_card(
        ctx.connection,
        session_id=ctx.session_id,
        tool_call_id=event.tool_call_id,
        connection_id=None,
        account=ctx.harness_name,
        kind=AUTO_REVIEW_CARD,
        payload={
            "tool": event.tool_name,
            "arguments": event.arguments,
            "reason": reason,
            "rule": rule_text,
            "replaces": None,
            "review_failed": False,
            "failure": None,
            "holds": None,
            "evidence": None,
            "context": None,
            "device_id": ctx.device_id,
            RETRIED_IN_ITS_RUN_KEY: True,
        },
        summary=f"{ctx.harness_name}: {event.title}",
        now=now,
    )
    auto_review_blocks.carded(ctx.connection, block.id, card.id)
    if (pub := _card_publisher(ctx.card_desk)) is not None:
        pub.request_card(card.id)
    return await _wait_for_acp_card(ctx, card.id, event.tool_name)


async def _wait_for_acp_card(
    ctx: _PumpContext, card_id: str, tool_name: str
) -> AcpPermissionDecision:
    loop = asyncio.get_running_loop()
    changed = asyncio.Event()
    deadline = loop.time() + max(0.0, ctx.approval_timeout_s)

    def _wake() -> None:
        loop.call_soon_threadsafe(changed.set)

    unsub = subscribe(ctx.connection, _wake)
    try:
        while True:
            changed.clear()
            card = approvals.find_card(ctx.connection, card_id)
            if card is None:
                return "cancelled"
            if card.status in {"sending", "sent"}:
                now = ctx.clock().timestamp()
                approvals.heard(ctx.connection, card_id, now=now)
                block = auto_review_blocks.of_card(ctx.connection, card_id)
                if block is not None and block.decision == "always_allowed":
                    code_sessions.grant_session_allow(
                        ctx.connection, ctx.session_id, "tool", tool_name, now=now
                    )
                    return "allow_always"
                return "allow_once"
            if card.status in {"dismissed", "failed", "unknown"}:
                approvals.heard(ctx.connection, card_id, now=ctx.clock().timestamp())
                return "reject_once"
            if ctx.control.stop_requested or ctx.control.stopped.is_set():
                _dismiss_pending_acp_card(ctx, card_id)
                raise CallCancelled
            remaining = deadline - loop.time()
            if remaining <= 0:
                _dismiss_pending_acp_card(ctx, card_id, problem="Approval request timed out.")
                return "cancelled"
            db_wait = asyncio.create_task(changed.wait())
            stop_wait = asyncio.create_task(ctx.control.stopped.wait())
            try:
                await asyncio.wait(
                    {db_wait, stop_wait},
                    timeout=min(remaining, _APPROVAL_POLL_INTERVAL_S),
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                for waiter in (db_wait, stop_wait):
                    if not waiter.done():
                        waiter.cancel()
                        with suppress(asyncio.CancelledError):
                            await waiter
    finally:
        unsub()


async def _handle_decoded_line(
    write_json: _JsonWriter,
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
        if isinstance(drv_event, StdinWrite):
            await write_json(drv_event.payload)
        elif isinstance(drv_event, PermissionRequestEvent):
            try:
                decision = await _resolve_acp_permission(ctx, drv_event)
            except CallCancelled:
                cancelled_reply = acp_permission_response(
                    drv_event.request_id, drv_event.options, "cancelled"
                )
                await write_json(cancelled_reply)
                raise
            reply = acp_permission_response(drv_event.request_id, drv_event.options, decision)
            await write_json(reply)
        elif (run_event := _translate_event(drv_event, ctx, now)) is not None:
            out.append(run_event)
    return out


async def _handle_stdout_line(
    proc: asyncio.subprocess.Process,
    parser: DriverParser,
    ctx: _PumpContext,
    raw: bytes,
) -> list[RunEvent]:
    text = raw.decode("utf-8", errors="replace").rstrip("\r\n")

    async def _write(payload: JsonObject) -> None:
        await _write_json_line(proc.stdin, payload)

    return await _handle_decoded_line(_write, parser, ctx, text)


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


async def _load_acp_mcp_servers(
    connection: sqlite3.Connection,
    *,
    providers: ProviderAccess | None,
    now: float,
    include_stdio: bool,
) -> tuple[AcpMcpServer, ...]:
    """Load connected Atlas `custom_mcp` servers for forwarding into an ACP session."""
    loaded: list[AcpMcpServer] = []
    for saved in custom_mcp.listing(connection):
        if saved.state != "connected":
            continue
        if saved.transport == "stdio":
            if not include_stdio or not saved.command.strip():
                continue
            try:
                env_map = custom_mcp_conn.load_stdio_env(saved)
            except (ValueError, OSError, CredentialsShut) as error:
                logger.warning("skipping stdio MCP %s for ACP: %s", saved.name, error)
                continue
            loaded.append(
                AcpMcpServer(
                    name=saved.name,
                    transport="stdio",
                    command=saved.command,
                    args=saved.args,
                    env=tuple(sorted(env_map.items())),
                )
            )
            continue
        if not saved.url.strip():
            continue
        access = ""
        if saved.auth != "anonymous":
            try:
                if isinstance(providers, Providers):
                    access = await custom_mcp_conn.token(connection, providers, saved, now)
                else:
                    stored = load_tokens(saved.credential_id)
                    access = stored.access_token if stored is not None else ""
            except (ValueError, OSError, CredentialsShut) as error:
                logger.warning("skipping HTTP MCP %s for ACP: %s", saved.name, error)
                continue
        headers = (("Authorization", f"Bearer {access}"),) if access else ()
        transport = "sse" if saved.transport == "sse" else "http"
        loaded.append(
            AcpMcpServer(name=saved.name, transport=transport, url=saved.url, headers=headers)
        )
    return tuple(loaded)


def _launch_config(
    connection: sqlite3.Connection,
    session: CodeSession,
    task: tasks.Task,
    program: _Program,
    kept: ProgramSession | None,
    mcp_servers: tuple[AcpMcpServer, ...] = (),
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
        mcp_servers=mcp_servers,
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


def _remote_launch_config(
    connection: sqlite3.Connection,
    session: CodeSession,
    task: tasks.Task,
    descriptor: CodeHarnessDescriptor,
    kept: ProgramSession | None,
    mcp_servers: tuple[AcpMcpServer, ...] = (),
) -> TurnLaunchConfig:
    model = session.model_override
    prompt = code_handover.prompt(
        active_history(connection, session.session_id),
        _prompt_for_turn(connection, task),
        seen_through=kept.seen_through if kept is not None else 0,
        whole=None,
    )
    return TurnLaunchConfig(
        descriptor=descriptor,
        binary=descriptor.command,
        prompt=prompt,
        readable=None,
        workspace_root=session.workspace_root,
        approval_mode=session.approval_mode,
        model_override=model if model and takes_model(session.harness, model) else None,
        external_session_id=kept.program_session_id if kept is not None else None,
        mcp_servers=mcp_servers,
    )


async def _stop_remote_job(
    devices: DeviceLine, device_id: str, job_id: str, cancel_lines: list[str]
) -> None:
    with suppress(Exception):
        await devices.ask(
            "mac_commands",
            "code.external_stop",
            {"job_id": job_id, "cancel_lines": cancel_lines},
            within_s=_REMOTE_STOP_TIMEOUT_S,
            device_id=device_id,
            any_switch=True,
        )


async def _run_remote_program(
    descriptor: CodeHarnessDescriptor,
    device_id: str,
    devices: DeviceLine,
    cfg: TurnLaunchConfig,
    ctx: _PumpContext,
) -> AsyncGenerator[RunEvent]:
    """Drive one external harness turn on a connected remote `atlas node` or desktop device."""
    spec, parser = build_driver(cfg)
    ctx.keep_stdin_open = spec.keep_stdin_open
    start_params: JsonObject = {
        "workspace": cfg.workspace_root,
        "harness_id": descriptor.id,
        "harness_name": descriptor.name,
        "kind": descriptor.kind,
        "command": descriptor.command,
        "args": list(descriptor.args),
        "prompt": cfg.prompt,
        "approval_mode": cfg.approval_mode,
        "model_override": cfg.model_override,
        "default_model": descriptor.default_model,
        "external_session_id": cfg.external_session_id,
    }
    try:
        started = await devices.ask(
            "mac_commands",
            "code.external_start",
            start_params,
            within_s=_REMOTE_START_TIMEOUT_S,
            device_id=device_id,
            stopped=ctx.control.stopped,
        )
    except NotAnswered as error:
        if error.stopped or ctx.control.stop_requested:
            ctx.interrupted = True
            yield MessageComplete("interrupted", "")
            return
        yield MessageComplete("error", "", error=str(error))
        return
    except Refused as error:
        yield MessageComplete("error", "", error=str(error))
        return

    job_id = str(started.result["job_id"])
    cursor = 0
    exit_code: int | None = None
    running = bool(started.result.get("running", True))

    async def _write_remote(payload: JsonObject) -> None:
        encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        await devices.ask(
            "mac_commands",
            "code.external_stdin",
            {"job_id": job_id, "lines": [encoded], "close_stdin": False},
            within_s=_REMOTE_STDIN_TIMEOUT_S,
            device_id=device_id,
            stopped=ctx.control.stopped,
        )

    try:
        while True:
            if ctx.control.stop_requested or ctx.control.stopped.is_set():
                ctx.interrupted = True
                break
            try:
                polled = await devices.ask(
                    "mac_commands",
                    "code.external_poll",
                    {"job_id": job_id, "cursor": cursor, "seconds": _REMOTE_POLL_WAIT_S},
                    within_s=_REMOTE_POLL_RPC_TIMEOUT_S,
                    device_id=device_id,
                    changes=False,
                    stopped=ctx.control.stopped,
                )
            except NotAnswered as error:
                if error.stopped or ctx.control.stop_requested:
                    ctx.interrupted = True
                    break
                yield MessageComplete("error", ctx.recorder.reply_text, error=str(error))
                return
            except Refused as error:
                yield MessageComplete("error", ctx.recorder.reply_text, error=str(error))
                return

            res = polled.result
            raw_lines = res.get("lines")
            lines = (
                [str(ln) for ln in cast(list[object], raw_lines)]
                if isinstance(raw_lines, list)
                else []
            )
            cursor = int(res.get("next_cursor", cursor + len(lines)))
            running = bool(res.get("running", False))
            raw_exit = res.get("exit_code")
            exit_code = int(raw_exit) if isinstance(raw_exit, int) else None

            try:
                for line in lines:
                    for run_event in await _handle_decoded_line(_write_remote, parser, ctx, line):
                        yield run_event
                    if ctx.done is not None and ctx.keep_stdin_open:
                        with suppress(Exception):
                            await devices.ask(
                                "mac_commands",
                                "code.external_stdin",
                                {"job_id": job_id, "lines": [], "close_stdin": True},
                                within_s=_REMOTE_STDIN_TIMEOUT_S,
                                device_id=device_id,
                            )
                        running = False
                        break
            except CallCancelled:
                ctx.interrupted = True
                break
            except NotAnswered as error:
                if error.stopped or ctx.control.stop_requested:
                    ctx.interrupted = True
                    break
                yield MessageComplete("error", ctx.recorder.reply_text, error=str(error))
                return

            if ctx.done is not None and ctx.keep_stdin_open:
                break
            if not running:
                break
    finally:
        cancel_lines = (
            [
                json.dumps(msg, separators=(",", ":"), ensure_ascii=False)
                for msg in parser.cancel_messages()
            ]
            if ctx.interrupted
            else []
        )
        if running or ctx.interrupted or ctx.keep_stdin_open:
            await _stop_remote_job(devices, device_id, job_id, cancel_lines)
    yield _final_event(descriptor, ctx, exit_code)


async def stream_external_turn(
    connection: sqlite3.Connection,
    session: CodeSession,
    task: tasks.Task,
    control: RunControl,
    *,
    clock: Clock,
    devices: DeviceLine | None = None,
    card_desk: CardDesk | None = None,
    providers: ProviderAccess | None = None,
    approval_timeout_s: float = DEFAULT_APPROVAL_TIMEOUT_S,
) -> AsyncGenerator[RunEvent]:
    """Run one turn on an external CLI harness (locally or on a paired remote `atlas node`) and
    stream normalized Atlas Code `RunEvent`s. A program that no longer has its conversation is
    started afresh, once, on Atlas's record."""
    try:
        remote = _is_remote(session)
        if remote:
            descriptor = _resolve_descriptor(session)
            if isinstance(descriptor, str):
                yield MessageComplete("error", "", error=descriptor)
                return
            if devices is None or session.device_id is None:
                yield MessageComplete(
                    "error",
                    "",
                    error=(
                        "No remote device connection is available for this session. "
                        "Reconnect your remote device and try again."
                    ),
                )
                return
            await code_run.capture_remote_turn_checkpoint(connection, devices, task)
            mcp_servers = (
                await _load_acp_mcp_servers(
                    connection,
                    providers=providers,
                    now=clock().timestamp(),
                    include_stdio=False,
                )
                if descriptor.kind == "acp"
                else ()
            )
            while True:
                kept = code_program_sessions.get(connection, session.session_id, session.harness)
                seen = kept.seen_through if kept is not None else 0
                cfg = _remote_launch_config(
                    connection, session, task, descriptor, kept, mcp_servers
                )
                ctx = _PumpContext(
                    connection,
                    session.session_id,
                    task.id,
                    session.harness,
                    descriptor.name,
                    session.device_id,
                    seen,
                    control,
                    clock,
                    card_desk=card_desk,
                    approval_timeout_s=approval_timeout_s,
                )
                final = MessageComplete("error", "")
                async for event in _run_remote_program(
                    descriptor, session.device_id, devices, cfg, ctx
                ):
                    if isinstance(event, MessageComplete):
                        final = event
                    else:
                        yield event
                if cfg.external_session_id is None or not _lost_its_conversation(ctx):
                    break
                code_program_sessions.forget(connection, session.session_id, session.harness)
        else:
            validated = _validate_target(session)
            if isinstance(validated, str):
                yield MessageComplete("error", "", error=validated)
                return
            code_run.turn_settings(connection, task, "auto")
            mcp_servers = (
                await _load_acp_mcp_servers(
                    connection,
                    providers=providers,
                    now=clock().timestamp(),
                    include_stdio=True,
                )
                if validated[0].kind == "acp"
                else ()
            )
            with code_handover.whole_record() as whole:
                program = _Program(*validated, whole)
                while True:
                    kept = code_program_sessions.get(
                        connection, session.session_id, session.harness
                    )
                    seen = kept.seen_through if kept is not None else 0
                    cfg = _launch_config(connection, session, task, program, kept, mcp_servers)
                    ctx = _PumpContext(
                        connection,
                        session.session_id,
                        task.id,
                        session.harness,
                        program.descriptor.name,
                        session.device_id,
                        seen,
                        control,
                        clock,
                        card_desk=card_desk,
                        approval_timeout_s=approval_timeout_s,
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
