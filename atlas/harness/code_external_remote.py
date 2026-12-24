"""Interactive ACP approval card bridging, MCP server loading, and remote `atlas node` execution
for external Atlas Code harnesses."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Protocol, cast

from atlas import process_families
from atlas.card_kinds import AUTO_REVIEW_CARD
from atlas.config import calendar_timezone
from atlas.config_coding_agents import CodeHarnessDescriptor
from atlas.harness import code_external_acp as acp
from atlas.harness import code_external_drivers as drv
from atlas.harness import sent_pictures
from atlas.harness.code_advisor import CodeAdvisorCallable
from atlas.harness.code_external_acp import AcpMcpServer, PermissionRequestEvent
from atlas.harness.code_external_drivers import DriverParser, TurnLaunchConfig
from atlas.harness.code_program_json import JsonObject
from atlas.harness.control import (
    ENDED_FIRST,
    CallCancelled,
    Correction,
    CorrectionRefused,
    RunControl,
)
from atlas.harness.events import CorrectionTaken, MessageComplete, RunEvent
from atlas.harness.rep_time import api_content
from atlas.store import approvals, auto_review_blocks, code_sessions, custom_mcp, tasks
from atlas.store.auto_review_blocks import RETRIED_IN_ITS_RUN_KEY
from atlas.store.db import subscribe, transaction
from atlas.store.sessions import DisplayMetadata, Message, ToolCall, add_message
from atlas.tools.registry import CardDesk, DeviceLine

DEFAULT_APPROVAL_TIMEOUT_S = 300.0
_APPROVAL_WAIT_SLICE_S = 0.05
STEER_POLL_SLICE_S = 0.05
_REMOTE_STEER_POLL_S = 0.15
STEER_CANCEL_GRACE_S = 1.0
_REMOTE_START_TIMEOUT_S = 30.0
_REMOTE_POLL_WAIT_S = 15.0
_REMOTE_POLL_RPC_TIMEOUT_S = 25.0
_REMOTE_STDIN_TIMEOUT_S = 15.0
_REMOTE_STOP_TIMEOUT_S = 10.0

type JsonWriter = Callable[[JsonObject], Awaitable[None]]
type LineHandler = Callable[[JsonWriter, DriverParser, str], Awaitable[list[RunEvent]]]
type FinalEventBuilder = Callable[[CodeHarnessDescriptor, int | None], MessageComplete]
type SteerHandler = Callable[[DriverParser, JsonWriter], Awaitable[tuple[list[RunEvent], bool]]]
type McpServerLoader = Callable[
    [sqlite3.Connection, float, bool], Awaitable[tuple[AcpMcpServer, ...]]
]


class _CardPublisher(Protocol):
    def request_card(self, card_id: str) -> None: ...
    def publish_card(self, card_id: str) -> None: ...


class _McpCapableDesk(Protocol):
    async def load_mcp_servers(
        self, database: sqlite3.Connection, *, now: float, include_stdio: bool
    ) -> tuple[AcpMcpServer, ...]: ...


async def write_json_line(stdin: asyncio.StreamWriter | None, payload: JsonObject) -> None:
    if stdin is None or stdin.is_closing():
        return
    encoded = (json.dumps(payload, separators=(",", ":"), ensure_ascii=False) + "\n").encode(
        "utf-8"
    )
    with suppress(BrokenPipeError, ConnectionResetError, OSError):
        stdin.write(encoded)
        await stdin.drain()


def close_stdin(stdin: asyncio.StreamWriter | None) -> None:
    if stdin is not None and not stdin.is_closing():
        with suppress(OSError):
            stdin.close()


async def tell_stdin(stdin: asyncio.StreamWriter | None, prompt: str) -> None:
    """The whole prompt and nothing after it, as `echo prompt | program` gives it."""
    assert stdin is not None
    with suppress(BrokenPipeError, ConnectionResetError, OSError):
        stdin.write(prompt.encode("utf-8"))
        await stdin.drain()
    close_stdin(stdin)


async def shutdown_process(
    proc: asyncio.subprocess.Process, family: process_families.Family, *, grace_s: float
) -> None:
    if proc.returncode is not None:
        family.stop()
        return
    family.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=grace_s)
    except TimeoutError:
        family.stop()
        with suppress(OSError):
            await proc.wait()
    else:
        family.stop()


@dataclass
class _ToolSegment:
    lead_text: str = ""
    calls: list[ToolCall] = field(default_factory=list[ToolCall])
    ends: dict[str, drv.ToolEndEvent] = field(default_factory=dict[str, drv.ToolEndEvent])


class TurnRecorder:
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

    def add_tool_begin(self, event: drv.ToolBeginEvent) -> None:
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

    def add_tool_end(self, event: drv.ToolEndEvent) -> None:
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
        self, connection: sqlite3.Connection, task: tasks.Task, *, now: float, interrupted: bool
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
                    meta = DisplayMetadata(
                        ok=end.ok if end is not None else False,
                        summary=end.summary if end is not None else "Stopped before finishing.",
                    )
                    msg = Message(
                        "tool",
                        end.stored_output if end is not None else "",
                        tool_call_id=call.call_id,
                        tool_name=call.name,
                        display_metadata=meta,
                    )
                    add_message(connection, task.session_id, msg, now=now, task_id=task.id)
            if trailing or interrupted:
                done_msg = Message(
                    "assistant", trailing, display_metadata=DisplayMetadata(interrupted=interrupted)
                )
                add_message(connection, task.session_id, done_msg, now=now, task_id=task.id)


@dataclass(frozen=True)
class ExternalTurnDeps:
    """Optional runtime dependencies handed into external harness turns by `Agent`."""

    devices: DeviceLine | None = None
    card_desk: CardDesk | None = None
    approval_timeout_s: float = DEFAULT_APPROVAL_TIMEOUT_S
    load_mcp_servers: McpServerLoader | None = None
    ask_advisor: CodeAdvisorCallable | None = None


def _store_one_correction(
    connection: sqlite3.Connection,
    session_id: str,
    task_id: str,
    correction: Correction,
    *,
    now: datetime,
) -> tuple[Correction, int]:
    with transaction(connection):
        prepared = (
            replace(correction, told=correction.prepare())
            if correction.prepare is not None
            else correction
        )
        sent_text = prepared.told or prepared.text
        msg = Message(
            "user",
            prepared.text,
            api_content=api_content(
                sent_text, now=now, zone=None, calendar_zone=calendar_timezone()
            ),
            display_metadata=DisplayMetadata(out_of_band=True),
        )
        message_id = add_message(connection, session_id, msg, now=now.timestamp(), task_id=task_id)
        if correction.on_recorded is not None:
            correction.on_recorded(message_id)
    if correction.pictures:
        sent_pictures.remember(session_id, message_id, correction.pictures)
    return prepared, message_id


async def drain_external_corrections(
    connection: sqlite3.Connection,
    session_id: str,
    task_id: str,
    control: RunControl,
    *,
    now: datetime,
) -> tuple[list[CorrectionTaken], str]:
    """Drain waiting mid-turn user corrections, store each in SQLite, and resolve its future."""
    corrections = control.take_corrections()
    if not corrections:
        return [], ""
    accepted: list[tuple[Correction, int]] = []
    for index, correction in enumerate(corrections):
        try:
            prepared, message_id = _store_one_correction(
                connection, session_id, task_id, correction, now=now
            )
        except CorrectionRefused as refused:
            if not correction.taken.done():
                correction.taken.set_exception(refused)
            continue
        except BaseException:
            for left in corrections[index:]:
                if not left.taken.done():
                    left.taken.set_exception(CorrectionRefused(ENDED_FIRST))
            raise
        accepted.append((prepared, message_id))
        if not correction.taken.done():
            correction.taken.set_result(message_id)
    if not accepted:
        return [], ""
    await asyncio.sleep(0)  # noqa: TID251 - yields to the event loop, waits for nothing
    events = [CorrectionTaken(mid, corr.text) for corr, mid in accepted]
    prompt = "\n\n".join((corr.told or corr.text) for corr, _ in accepted)
    return events, prompt


@dataclass(frozen=True)
class ApprovalTarget:
    """Session and task context for bridging one ACP permission request to an Atlas card."""

    connection: sqlite3.Connection
    session_id: str
    task_id: str
    harness_name: str
    device_id: str | None
    control: RunControl
    now: Callable[[], float]
    card_desk: CardDesk | None = None
    timeout_s: float = DEFAULT_APPROVAL_TIMEOUT_S


def _card_publisher(card_desk: CardDesk | None) -> _CardPublisher | None:
    if card_desk is None:
        return None
    if callable(getattr(card_desk, "request_card", None)) and callable(
        getattr(card_desk, "publish_card", None)
    ):
        return cast(_CardPublisher, card_desk)
    return None


def _dismiss_pending_acp_card(
    target: ApprovalTarget, card_id: str, *, problem: str | None = None
) -> None:
    now = target.now()
    current = approvals.find_card(target.connection, card_id)
    if current is not None and current.status == "pending":
        approvals.dismiss(target.connection, card_id, now=now, by=None, problem=problem)
    approvals.heard(target.connection, card_id, now=now)
    if (pub := _card_publisher(target.card_desk)) is not None:
        pub.publish_card(card_id)


def _create_acp_approval_card(target: ApprovalTarget, event: PermissionRequestEvent) -> str:
    now = target.now()
    offers_always = any(opt.kind == "allow_always" for opt in event.options)
    rule_text = f"Allow {target.harness_name} to run {event.title}" if offers_always else None
    reason = f"{target.harness_name} requested permission to run {event.title}."
    block = auto_review_blocks.record(
        target.connection,
        session_id=target.session_id,
        task_id=target.task_id,
        tool=event.tool_name,
        arguments=event.arguments,
        account=target.harness_name,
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
        target.connection,
        session_id=target.session_id,
        tool_call_id=event.tool_call_id,
        connection_id=None,
        account=target.harness_name,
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
            "device_id": target.device_id,
            RETRIED_IN_ITS_RUN_KEY: True,
        },
        summary=f"{target.harness_name}: {event.title}",
        now=now,
    )
    auto_review_blocks.carded(target.connection, block.id, card.id)
    if (pub := _card_publisher(target.card_desk)) is not None:
        pub.request_card(card.id)
    return card.id


def _poll_card_decision(
    target: ApprovalTarget, card_id: str, tool_name: str
) -> acp.AcpPermissionDecision | None:
    card = approvals.find_card(target.connection, card_id)
    if card is None:
        return "cancelled"
    if card.status in {"sending", "sent"}:
        now = target.now()
        approvals.heard(target.connection, card_id, now=now)
        block = auto_review_blocks.of_card(target.connection, card_id)
        if block is not None and block.decision == "always_allowed":
            code_sessions.grant_session_allow(
                target.connection, target.session_id, "tool", tool_name, now=now
            )
            return "allow_always"
        return "allow_once"
    if card.status in {"dismissed", "failed", "unknown"}:
        approvals.heard(target.connection, card_id, now=target.now())
        return "reject_once"
    return None


async def _resolve_acp_permission(
    target: ApprovalTarget, event: PermissionRequestEvent
) -> acp.AcpPermissionDecision:
    """Create an Atlas approval card for `event` and wait for Allow/Always/Deny/Stop/timeout."""
    if code_sessions.has_session_allow(
        target.connection, target.session_id, "tool", event.tool_name
    ):
        return "allow_always"
    card_id = _create_acp_approval_card(target, event)
    loop = asyncio.get_running_loop()
    changed = asyncio.Event()
    deadline = loop.time() + max(0.0, target.timeout_s)  # real clock: a timeout

    def _wake() -> None:
        loop.call_soon_threadsafe(changed.set)

    unsub = subscribe(target.connection, _wake)
    try:
        while True:
            changed.clear()
            if (decided := _poll_card_decision(target, card_id, event.tool_name)) is not None:
                return decided
            if target.control.stop_requested or target.control.stopped.is_set():
                _dismiss_pending_acp_card(target, card_id)
                raise CallCancelled
            remaining = deadline - loop.time()  # real clock: a timeout
            if remaining <= 0:
                _dismiss_pending_acp_card(target, card_id, problem="Approval request timed out.")
                return "cancelled"
            with suppress(TimeoutError):
                await asyncio.wait_for(
                    changed.wait(), timeout=min(remaining, _APPROVAL_WAIT_SLICE_S)
                )
    finally:
        unsub()


async def answer_acp_permission(
    write_json: JsonWriter, target: ApprovalTarget, event: PermissionRequestEvent
) -> None:
    """Resolve `event` interactively and send its ACP JSON-RPC response over `write_json`."""
    try:
        decision = await _resolve_acp_permission(target, event)
    except CallCancelled:
        await write_json(acp.acp_permission_response(event.request_id, event.options, "cancelled"))
        raise
    await write_json(acp.acp_permission_response(event.request_id, event.options, decision))


async def load_acp_mcp_servers(
    connection: sqlite3.Connection,
    *,
    deps: ExternalTurnDeps,
    now: float,
    include_stdio: bool,
) -> tuple[AcpMcpServer, ...]:
    """Load connected Atlas `custom_mcp` servers via the injected port, falling back to anonymous
    store entries when no credential loader was supplied."""
    if deps.load_mcp_servers is not None:
        return await deps.load_mcp_servers(connection, now, include_stdio)
    if deps.card_desk is not None and callable(getattr(deps.card_desk, "load_mcp_servers", None)):
        desk = cast(_McpCapableDesk, deps.card_desk)
        return await desk.load_mcp_servers(connection, now=now, include_stdio=include_stdio)
    loaded: list[AcpMcpServer] = []
    for saved in custom_mcp.listing(connection):
        if saved.state != "connected":
            continue
        if saved.transport == "stdio" and include_stdio and saved.command.strip():
            loaded.append(AcpMcpServer(saved.name, "stdio", saved.command, saved.args))
        elif saved.transport in {"http", "sse"} and saved.auth == "anonymous" and saved.url.strip():
            tr = "sse" if saved.transport == "sse" else "http"
            loaded.append(AcpMcpServer(name=saved.name, transport=tr, url=saved.url))
    return tuple(loaded)


def _was_stopped(error: Exception, control: RunControl) -> bool:
    return bool(getattr(error, "stopped", False)) or control.stop_requested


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


def _start_payload(descriptor: CodeHarnessDescriptor, cfg: TurnLaunchConfig) -> JsonObject:
    return {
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


@dataclass
class RemoteRunState:
    """Mutable state shared between the remote transport pump and the turn orchestrator."""

    keep_stdin_open: bool = False
    interrupted: bool = False
    done: bool = False
    steered: bool = False
    awaiting_steer_cancel: bool = False
    reply_text: Callable[[], str] = lambda: ""


@dataclass(frozen=True)
class RemoteRunRequest:
    descriptor: CodeHarnessDescriptor
    device_id: str
    devices: DeviceLine
    cfg: TurnLaunchConfig
    control: RunControl
    state: RemoteRunState
    handle_line: LineHandler
    build_final: FinalEventBuilder
    on_steer: SteerHandler | None = None


async def _poll_remote_batch(
    req: RemoteRunRequest, job_id: str, cursor: int, *, wait_s: float = _REMOTE_POLL_WAIT_S
) -> tuple[list[str], int, bool, int | None]:
    polled = await req.devices.ask(
        "mac_commands",
        "code.external_poll",
        {"job_id": job_id, "cursor": cursor, "seconds": wait_s},
        within_s=_REMOTE_POLL_RPC_TIMEOUT_S,
        device_id=req.device_id,
        changes=False,
        stopped=req.control.stopped,
    )
    res = polled.result
    raw_lines = res.get("lines")
    lines = [str(ln) for ln in cast(list[object], raw_lines)] if isinstance(raw_lines, list) else []
    next_cursor = int(res.get("next_cursor", cursor + len(lines)))
    running = bool(res.get("running", False))
    raw_exit = res.get("exit_code")
    exit_code = int(raw_exit) if isinstance(raw_exit, int) else None
    return lines, next_cursor, running, exit_code


async def _close_remote_stdin(req: RemoteRunRequest, job_id: str) -> None:
    with suppress(Exception):
        await req.devices.ask(
            "mac_commands",
            "code.external_stdin",
            {"job_id": job_id, "lines": [], "close_stdin": True},
            within_s=_REMOTE_STDIN_TIMEOUT_S,
            device_id=req.device_id,
        )


async def _start_remote_job(
    req: RemoteRunRequest,
) -> tuple[str, bool] | MessageComplete:
    try:
        started = await req.devices.ask(
            "mac_commands",
            "code.external_start",
            _start_payload(req.descriptor, req.cfg),
            within_s=_REMOTE_START_TIMEOUT_S,
            device_id=req.device_id,
            stopped=req.control.stopped,
        )
    except Exception as error:  # noqa: BLE001 - DeviceLine errors cross the module boundary
        if _was_stopped(error, req.control):
            req.state.interrupted = True
            return MessageComplete("interrupted", "")
        return MessageComplete("error", "", error=str(error))
    return str(started.result["job_id"]), bool(started.result.get("running", True))


def _remote_cancel_lines(parser: DriverParser, *, interrupted: bool) -> list[str]:
    if not interrupted:
        return []
    return [
        json.dumps(msg, separators=(",", ":"), ensure_ascii=False)
        for msg in parser.cancel_messages()
    ]


def _stop_signalled(control: RunControl) -> bool:
    return control.stop_requested or control.stopped.is_set()


def _make_remote_writer(req: RemoteRunRequest, job_id: str) -> JsonWriter:
    async def _write(payload: JsonObject) -> None:
        encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        await req.devices.ask(
            "mac_commands",
            "code.external_stdin",
            {"job_id": job_id, "lines": [encoded], "close_stdin": False},
            within_s=_REMOTE_STDIN_TIMEOUT_S,
            device_id=req.device_id,
            stopped=req.control.stopped,
        )

    return _write


async def _handle_remote_lines(
    req: RemoteRunRequest,
    parser: DriverParser,
    writer: JsonWriter,
    job_id: str,
    lines: list[str],
) -> tuple[list[RunEvent], bool]:
    out: list[RunEvent] = []
    for line in lines:
        out.extend(await req.handle_line(writer, parser, line))
        if not req.state.done:
            continue
        wants_steer = (
            req.state.awaiting_steer_cancel
            or (req.state.keep_stdin_open and parser.can_steer() and req.control.has_corrections)
        ) and not _stop_signalled(req.control)
        if wants_steer and req.on_steer is not None:
            steer_events, continued = await req.on_steer(parser, writer)
            out.extend(steer_events)
            if continued:
                req.state.done = req.state.awaiting_steer_cancel = req.state.steered = False
                continue
        if req.state.keep_stdin_open:
            await _close_remote_stdin(req, job_id)
            return out, True
    return out, False


async def _poll_with_steer(
    req: RemoteRunRequest,
    parser: DriverParser,
    writer: JsonWriter,
    job_id: str,
    cursor: int,
) -> tuple[list[str], int, bool, int | None] | None:
    if not req.state.keep_stdin_open:
        return await _poll_remote_batch(req, job_id, cursor)
    loop = asyncio.get_running_loop()
    cancel_deadline: float | None = None
    if req.state.awaiting_steer_cancel:
        cancel_deadline = loop.time() + STEER_CANCEL_GRACE_S  # real clock: a timeout
    while not _stop_signalled(req.control):
        if (
            not req.state.awaiting_steer_cancel
            and parser.can_steer()
            and req.control.has_corrections
        ):
            req.state.awaiting_steer_cancel = True
            req.state.steered = True
            cancel_deadline = loop.time() + STEER_CANCEL_GRACE_S  # real clock: a timeout
            for msg in parser.cancel_messages():
                await writer(msg)
        lines, next_cursor, running, exit_code = await _poll_remote_batch(
            req, job_id, cursor, wait_s=_REMOTE_STEER_POLL_S
        )
        if lines or not running:
            return lines, next_cursor, running, exit_code
        if (
            req.state.awaiting_steer_cancel
            and cancel_deadline is not None
            and loop.time() >= cancel_deadline  # real clock: a timeout
        ):
            return None
        cursor = next_cursor
    raise CallCancelled


async def run_remote_program(req: RemoteRunRequest) -> AsyncGenerator[RunEvent]:
    """Drive one external harness turn on a connected remote `atlas node` or desktop device."""
    spec, parser = drv.build_driver(req.cfg)
    req.state.keep_stdin_open = spec.keep_stdin_open
    started = await _start_remote_job(req)
    if isinstance(started, MessageComplete):
        yield started
        return
    job_id, running = started
    writer = _make_remote_writer(req, job_id)
    exit_code: int | None = None
    cursor = 0
    try:
        while running and not _stop_signalled(req.control):
            try:
                batch = await _poll_with_steer(req, parser, writer, job_id, cursor)
                if batch is None:
                    break
                lines, cursor, running, exit_code = batch
                events, finished = await _handle_remote_lines(req, parser, writer, job_id, lines)
                for ev in events:
                    yield ev
                if finished:
                    running = False
            except CallCancelled:
                req.state.interrupted = True
                break
            except Exception as error:  # noqa: BLE001 - DeviceLine errors cross the module boundary
                if _was_stopped(error, req.control):
                    req.state.interrupted = True
                    break
                yield MessageComplete("error", req.state.reply_text(), error=str(error))
                return
        req.state.interrupted = req.state.interrupted or _stop_signalled(req.control)
    finally:
        send_cancel = req.state.interrupted or (
            req.state.steered and not req.state.awaiting_steer_cancel
        )
        cancel_lines = _remote_cancel_lines(parser, interrupted=send_cancel)
        if running or req.state.interrupted or req.state.keep_stdin_open:
            await _stop_remote_job(req.devices, req.device_id, job_id, cancel_lines)
    yield req.build_final(req.descriptor, exit_code)
