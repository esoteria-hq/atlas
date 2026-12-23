"""Protocol launch specifications and streaming NDJSON/JSON-RPC parsers for external Atlas Code
harnesses (`claude_code`, `codex`, `pi`, and `acp:*`)."""

from __future__ import annotations

import difflib
import json
import os
import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal, Protocol, cast

from atlas.config_coding_agents import CodeHarnessDescriptor
from atlas.harness.code_program_json import (
    JsonObject,
    as_dict,
    as_list,
    parse_object,
    text_at,
    text_in,
)
from atlas.harness.code_program_limits import Refusal, refusal_of
from atlas.harness.code_step_detail import OUTPUT_CHARS
from atlas.store.code_sessions import CodeApprovalMode

type _Handler = Callable[[JsonObject], list["DriverEvent"]]

_ACP_INIT, _ACP_SESS, _ACP_MODEL, _ACP_TURN = "init-1", "sess-1", "model-1", "turn-1"
_ACP_READONLY_KINDS = frozenset({"read", "search", "fetch"})
_ACP_READONLY_TOOLS = frozenset({"CodeRead", "CodeGrep", "CodeGlob"})
_ACP_TERMINAL = frozenset({"completed", "failed", "cancelled"})

_TOOL_ALIASES: dict[str, str] = {
    alias: canonical
    for canonical, aliases in (
        ("CodeRead", "read read_file view_file coderead"),
        (
            "CodeEdit",
            "edit multiedit multi_edit apply_patch file_change str_replace str_replace_editor "
            "codeedit",
        ),
        ("CodeWrite", "write write_file create_file codewrite"),
        ("CodeGrep", "grep search grep_search ripgrep codegrep"),
        ("CodeGlob", "glob find ls list_dir find_by_name codeglob"),
        ("CodeShell", "bash shell command_execution execute terminal run_command codeshell"),
    )
    for alias in aliases.split()
}
_PATH_ALIASES = ("file_path", "filepath", "file", "target_file")
_ARG_ALIASES: dict[str, tuple[str, tuple[str, ...]]] = {
    "CodeRead": ("path", _PATH_ALIASES),
    "CodeEdit": ("path", _PATH_ALIASES),
    "CodeWrite": ("path", _PATH_ALIASES),
    "CodeGrep": ("pattern", ("query", "regex", "glob")),
    "CodeGlob": ("pattern", ("query", "regex", "glob")),
    "CodeShell": ("command", ("cmd", "script")),
}


type AcpMcpTransport = Literal["stdio", "http", "sse"]


@dataclass(frozen=True)
class AcpMcpServer:
    """One Atlas MCP server forwarded into an ACP `session/new` or `session/load` request."""

    name: str
    transport: AcpMcpTransport
    command: str = ""
    args: tuple[str, ...] = ()
    env: tuple[tuple[str, str], ...] = ()
    url: str = ""
    headers: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class TurnLaunchConfig:
    """Inputs needed to launch one external coding harness turn."""

    descriptor: CodeHarnessDescriptor
    binary: str
    prompt: str
    workspace_root: str
    approval_mode: CodeApprovalMode
    model_override: str | None = None
    external_session_id: str | None = None
    # A folder outside the workspace the program may read, on top of it.
    readable: str | None = None
    mcp_servers: tuple[AcpMcpServer, ...] = ()


@dataclass(frozen=True)
class LaunchSpec:
    """How to spawn an external coding CLI for one turn."""

    argv: tuple[str, ...]
    initial_stdin: tuple[JsonObject, ...] = ()
    # The whole prompt, for a program that reads it from stdin: a command line is cut at 32 KiB on
    # Windows (8 KiB through npm's `.cmd`), and any program on the computer can read it.
    told: str | None = None
    extra_env: Mapping[str, str] = field(default_factory=dict[str, str])
    keep_stdin_open: bool = False


@dataclass(frozen=True)
class SessionCaptured:
    external_session_id: str


@dataclass(frozen=True)
class ThoughtEvent:
    text: str


@dataclass(frozen=True)
class TextEvent:
    text: str


@dataclass(frozen=True)
class ToolBeginEvent:
    call_id: str
    name: str
    arguments: JsonObject


@dataclass(frozen=True)
class ToolDeltaEvent:
    call_id: str
    chunk: str
    stream: Literal["stdout", "stderr"] = "stdout"


@dataclass(frozen=True)
class ToolEndEvent:
    call_id: str
    name: str
    ok: bool
    summary: str
    detail: JsonObject | None = None
    stored_output: str = ""


@dataclass(frozen=True)
class StdinWrite:
    payload: JsonObject


type AcpPermissionDecision = Literal["allow_once", "allow_always", "reject_once", "cancelled"]


@dataclass(frozen=True)
class AcpPermissionOption:
    """One selectable permission choice offered by an ACP agent."""

    option_id: str
    kind: str
    name: str = ""


@dataclass(frozen=True)
class PermissionRequestEvent:
    """An ACP `session/request_permission` prompt awaiting interactive user approval in ask mode."""

    request_id: object
    tool_call_id: str
    tool_name: str
    title: str
    tool_kind: str
    arguments: JsonObject
    options: tuple[AcpPermissionOption, ...]


@dataclass(frozen=True)
class TurnDoneEvent:
    error: str | None = None
    fallback_text: str = ""
    cancelled: bool = False
    refusal: Refusal | None = None
    # When the limit it refused at resets (Unix seconds), when the program said so in its data.
    resets_at: float | None = None


type DriverEvent = (
    SessionCaptured
    | ThoughtEvent
    | TextEvent
    | ToolBeginEvent
    | ToolDeltaEvent
    | ToolEndEvent
    | StdinWrite
    | PermissionRequestEvent
    | TurnDoneEvent
)


class DriverParser(Protocol):
    """Stateful line-by-line protocol parser for one external harness turn."""

    def feed_line(self, line: str) -> list[DriverEvent] | None: ...
    def cancel_messages(self) -> list[JsonObject]: ...


def _failed(error: str) -> TurnDoneEvent:
    return TurnDoneEvent(error=error, refusal=refusal_of(error))


def canonical_tool_name(raw_name: str, *, tool_kind: str = "") -> str:
    """Map an external CLI tool name (or ACP kind) onto Atlas Code's canonical tool name."""
    cleaned = raw_name.strip()
    if mapped := _TOOL_ALIASES.get(cleaned.lower()):
        return mapped
    if tool_kind and (mapped_kind := _TOOL_ALIASES.get(tool_kind.strip().lower())):
        return mapped_kind
    return cleaned or "tool"


def normalize_tool_arguments(canonical_name: str, raw_args: object) -> JsonObject:
    """Normalize argument keys so Atlas Code step words and detail renderers read them cleanly."""
    args: JsonObject = dict(cast(JsonObject, raw_args)) if isinstance(raw_args, dict) else {}
    if mapping := _ARG_ALIASES.get(canonical_name):
        target_key, aliases = mapping
        if target_key not in args:
            for alt in aliases:
                if isinstance(args.get(alt), str) and args[alt]:
                    args[target_key] = args[alt]
                    break
    return args


def _diff_counts(diff: str) -> tuple[int, int]:
    lines = diff.splitlines()
    return (
        sum(1 for ln in lines if ln.startswith("+") and not ln.startswith("+++")),
        sum(1 for ln in lines if ln.startswith("-") and not ln.startswith("---")),
    )


def _edit_or_write_detail(
    tool: ToolBeginEvent, *, raw_output: str, ok: bool
) -> tuple[JsonObject | None, str, str]:
    path, is_write = text_at(tool.arguments, "path"), tool.name == "CodeWrite"
    diff = raw_output if ("@@" in raw_output or raw_output.startswith("--- ")) else ""
    if not diff:
        old = "" if is_write else text_at(tool.arguments, "old_string")
        new = text_at(tool.arguments, "content" if is_write else "new_string")
        if new or old:
            p = path or "file"
            udiff = difflib.unified_diff(
                old.splitlines(), new.splitlines(), f"a/{p}", f"b/{p}", lineterm=""
            )
            diff = "\n".join(udiff)
    added, removed = _diff_counts(diff) if diff else (0, 0)
    verb = (
        ("Wrote" if ok else "Failed to write")
        if is_write
        else ("Edited" if ok else "Failed to edit")
    )
    summary = f"{verb} {path or 'file'}"
    if not path:
        return None, raw_output, summary
    payload: JsonObject = {"path": path, "diff": diff, "added": added, "removed": removed}
    if is_write:
        payload["created"] = True
    kind = "write" if is_write else "edit"
    return {"kind": kind, **payload}, json.dumps(payload, ensure_ascii=False), summary


def _build_tool_end(
    tool: ToolBeginEvent, *, ok: bool, raw_output: str, exit_code: int | None = None
) -> ToolEndEvent:
    name, cid = tool.name, tool.call_id
    if name == "CodeRead":
        path = text_at(tool.arguments, "path")
        detail: JsonObject | None = {"kind": "read", "path": path} if path else None
        stored = json.dumps({"path": path, "content": raw_output[:4000]}, ensure_ascii=False)
        summary = f"{'Read' if ok else 'Failed to read'} {path}" if path else "Read"
        return ToolEndEvent(cid, name, ok, summary, detail=detail, stored_output=stored)
    if name in {"CodeEdit", "CodeWrite"}:
        detail, stored, summary = _edit_or_write_detail(tool, raw_output=raw_output, ok=ok)
        return ToolEndEvent(cid, name, ok, summary, detail=detail, stored_output=stored)
    if name in {"CodeGrep", "CodeGlob"}:
        count = sum(1 for ln in raw_output.splitlines() if ln.strip()) if ok else 0
        key, unit, suf = (
            ("total_matches", "match", "es") if name == "CodeGrep" else ("total_files", "file", "s")
        )
        stored = json.dumps({key: count, "output": raw_output[:4000]}, ensure_ascii=False)
        summary = f"Found {count} {unit}{'' if count == 1 else suf}" if ok else "Search failed"
        det: JsonObject = {"kind": "search", "match_count": count}
        return ToolEndEvent(cid, name, ok, summary, detail=det, stored_output=stored)
    if name == "CodeShell":
        code = exit_code if exit_code is not None else (0 if ok else 1)
        tail = (
            raw_output
            if len(raw_output) <= OUTPUT_CHARS
            else "…" + raw_output[-(OUTPUT_CHARS - 1) :]
        )
        payload: JsonObject = {"output": tail, "exit_code": code, "sandboxed": False}
        summary = "Ran command" if ok and code == 0 else f"Command exited {code}"
        stored = json.dumps(payload, ensure_ascii=False)
        det = {"kind": "shell", **payload}
        return ToolEndEvent(cid, name, ok, summary, detail=det, stored_output=stored)
    return ToolEndEvent(
        cid, name, ok, f"Completed {name}" if ok else f"{name} failed", stored_output=raw_output
    )


class _BaseParser:
    def __init__(self) -> None:
        self._pending: dict[str, ToolBeginEvent] = {}
        self._seq = 0

    def cancel_messages(self) -> list[JsonObject]:
        return []

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}-{self._seq}"

    def _start_tool(
        self, call_id: str, raw_name: str, raw_args: object, *, tool_kind: str = ""
    ) -> ToolBeginEvent | None:
        if call_id in self._pending:
            return None
        canonical = canonical_tool_name(raw_name, tool_kind=tool_kind)
        started = ToolBeginEvent(call_id, canonical, normalize_tool_arguments(canonical, raw_args))
        self._pending[call_id] = started
        return started

    def _dispatch(self, line: str, handlers: dict[str, _Handler]) -> list[DriverEvent] | None:
        obj = parse_object(line)
        if obj is None:
            return None
        handler = handlers.get(text_at(obj, "type"))
        return handler(obj) if handler is not None else []

    def _finish_tool(
        self, cid: str, fallback: str, *, ok: bool, raw_output: str, exit_code: int | None = None
    ) -> ToolEndEvent:
        tool = self._pending.pop(cid, ToolBeginEvent(cid, fallback, {}))
        return _build_tool_end(tool, ok=ok, raw_output=raw_output, exit_code=exit_code)


class _ClaudeCodeParser(_BaseParser):
    def __init__(self) -> None:
        super().__init__()
        self._streamed_text = self._streamed_thinking = self._any_text = False
        self._resets_at: float | None = None

    def feed_line(self, line: str) -> list[DriverEvent] | None:
        return self._dispatch(
            line,
            {
                "system": self._system_event,
                "stream_event": self._stream_event,
                "assistant": self._assistant_message,
                "user": self._user_message,
                "result": self._result_event,
                "rate_limit_event": self._limit_event,
            },
        )

    def _limit_event(self, obj: JsonObject) -> list[DriverEvent]:
        info = as_dict(obj.get("rate_limit_info")) or {}
        at = info.get("resetsAt")
        if info.get("status") == "rejected" and isinstance(at, int | float):
            self._resets_at = float(at)
        return []

    def _system_event(self, obj: JsonObject) -> list[DriverEvent]:
        sid = text_at(obj, "session_id")
        return [SessionCaptured(sid)] if sid else []

    def _stream_event(self, obj: JsonObject) -> list[DriverEvent]:
        event = as_dict(obj.get("event"))
        if event is None:
            return []
        if event.get("type") == "message_start":
            self._streamed_text = self._streamed_thinking = False
            return []
        delta = as_dict(event.get("delta")) if event.get("type") == "content_block_delta" else None
        if delta is None:
            return []
        out: list[DriverEvent] = []
        if delta.get("type") == "text_delta" and (text := text_at(delta, "text")):
            self._streamed_text = self._any_text = True
            out.append(TextEvent(text))
        elif delta.get("type") == "thinking_delta" and (thought := text_at(delta, "thinking")):
            self._streamed_thinking = True
            out.append(ThoughtEvent(thought))
        return out

    def _blocks(self, obj: JsonObject) -> list[JsonObject]:
        msg = as_dict(obj.get("message"))
        return [b for raw in (as_list(msg.get("content")) if msg else []) if (b := as_dict(raw))]

    def _assistant_message(self, obj: JsonObject) -> list[DriverEvent]:
        if text_at(obj, "error"):
            return []  # Its own notice in the model's place; the result says it as the failure.
        out: list[DriverEvent] = []
        for block in self._blocks(obj):
            btype = block.get("type")
            if btype == "thinking" and not self._streamed_thinking:
                if th := text_at(block, "thinking"):
                    out.append(ThoughtEvent(th))
            elif btype == "tool_use":
                cid = text_at(block, "id") or self._next_id("claude-call")
                raw_name = text_at(block, "name") or "tool"
                if started := self._start_tool(cid, raw_name, block.get("input")):
                    out.append(started)
            elif btype == "text" and not self._streamed_text and (txt := text_at(block, "text")):
                self._any_text = True
                out.append(TextEvent(txt))
        self._streamed_text = self._streamed_thinking = False
        return out

    def _user_message(self, obj: JsonObject) -> list[DriverEvent]:
        out: list[DriverEvent] = []
        for block in self._blocks(obj):
            if block.get("type") == "tool_result":
                cid = text_at(block, "tool_use_id")
                ok, raw = not bool(block.get("is_error")), text_in(block.get("content"))
                out.append(self._finish_tool(cid, "tool", ok=ok, raw_output=raw))
        return out

    def _result_event(self, obj: JsonObject) -> list[DriverEvent]:
        out: list[DriverEvent] = []
        if sid := text_at(obj, "session_id"):
            out.append(SessionCaptured(sid))
        result_text = text_at(obj, "result")
        if obj.get("is_error"):
            failed = _failed(result_text or "Claude Code reported an error.")
            out.append(replace(failed, resets_at=self._resets_at))
        else:
            fallback = result_text if (result_text and not self._any_text) else ""
            out.append(TurnDoneEvent(fallback_text=fallback))
        return out


class _CodexParser(_BaseParser):
    def __init__(self) -> None:
        super().__init__()
        self._cmd_len: dict[str, int] = {}
        self._msg_len: dict[str, int] = {}
        self._reasoned: set[str] = set()

    def feed_line(self, line: str) -> list[DriverEvent] | None:
        obj = parse_object(line)
        if obj is None:
            return None
        kind = text_at(obj, "type")
        if kind == "thread.started":
            tid = text_at(obj, "thread_id")
            return [SessionCaptured(tid)] if tid else []
        if kind in {"item.started", "item.updated", "item.completed"}:
            item = as_dict(obj.get("item"))
            return self._item_event(kind, item) if item is not None else []
        if kind == "turn.completed":
            return [TurnDoneEvent()]
        if kind in {"turn.failed", "error"}:
            err_dict = as_dict(obj.get("error"))
            raw_msg: object = (
                err_dict.get("message") if err_dict else (obj.get("message") or obj.get("error"))
            )
            return [_failed(str(raw_msg or "Codex reported an error."))]
        return []

    def _item_event(self, ev_type: str, item: JsonObject) -> list[DriverEvent]:
        item_id = text_at(item, "id") or self._next_id("codex-item")
        itype, completed = text_at(item, "type"), ev_type == "item.completed"
        out: list[DriverEvent] = []
        if itype == "reasoning":
            text = text_at(item, "text")
            if text and item_id not in self._reasoned:
                self._reasoned.add(item_id)
                out.append(ThoughtEvent(text))
        elif itype == "agent_message":
            text = text_at(item, "text")
            prev = self._msg_len.get(item_id, 0)
            if len(text) > prev:
                self._msg_len[item_id] = len(text)
                out.append(TextEvent(text[prev:]))
        elif itype == "command_execution":
            out = self._command_item(item_id, item, completed=completed)
        elif itype == "file_change":
            out = self._file_change_item(item_id, item, completed=completed)
        elif itype in {"mcp_tool_call", "web_search"}:
            out = self._generic_item(item_id, itype, item, completed=completed)
        return out

    def _command_item(
        self, item_id: str, item: JsonObject, *, completed: bool
    ) -> list[DriverEvent]:
        out: list[DriverEvent] = []
        cmd = text_at(item, "command")
        if started := self._start_tool(item_id, "CodeShell", {"command": cmd}):
            out.append(started)
        agg = text_at(item, "aggregated_output")
        prev = self._cmd_len.get(item_id, 0)
        if len(agg) > prev:
            self._cmd_len[item_id] = len(agg)
            out.append(ToolDeltaEvent(item_id, agg[prev:], "stdout"))
        if completed:
            raw_code = item.get("exit_code")
            code = raw_code if type(raw_code) is int else None
            ok = (code == 0) if code is not None else (item.get("status") != "failed")
            out.append(
                self._finish_tool(item_id, "CodeShell", ok=ok, raw_output=agg, exit_code=code)
            )
        return out

    def _file_change_item(
        self, item_id: str, item: JsonObject, *, completed: bool
    ) -> list[DriverEvent]:
        out: list[DriverEvent] = []
        changes = as_list(item.get("changes"))
        first = as_dict(changes[0]) if changes else None
        path = text_at(first, "path") if first else text_at(item, "path")
        if started := self._start_tool(item_id, "CodeEdit", {"path": path} if path else {}):
            out.append(started)
        if completed:
            ok, diff = item.get("status") != "failed", text_at(item, "diff")
            out.append(self._finish_tool(item_id, "CodeEdit", ok=ok, raw_output=diff))
        return out

    def _generic_item(
        self, item_id: str, itype: str, item: JsonObject, *, completed: bool
    ) -> list[DriverEvent]:
        out: list[DriverEvent] = []
        default_name = "WebSearch" if itype == "web_search" else "mcp_tool"
        raw_name = text_at(item, "tool") or text_at(item, "name") or default_name
        raw_args = item.get("arguments") or ({"query": item["query"]} if item.get("query") else {})
        if started := self._start_tool(item_id, raw_name, raw_args):
            out.append(started)
        if completed:
            ok = item.get("status") != "failed" and not item.get("error")
            raw_out = text_in(item.get("result") or item.get("error") or "")
            canon = canonical_tool_name(raw_name)
            out.append(self._finish_tool(item_id, canon, ok=ok, raw_output=raw_out))
        return out


class _PiParser(_BaseParser):
    def __init__(self) -> None:
        super().__init__()
        self._streamed_text = False

    def cancel_messages(self) -> list[JsonObject]:
        return [{"id": "a-1", "type": "abort"}]

    def feed_line(self, line: str) -> list[DriverEvent] | None:
        return self._dispatch(
            line,
            {
                "session": self._session_event,
                "message_update": self._message_update,
                "tool_execution_start": self._tool_start,
                "tool_execution_update": self._tool_update,
                "tool_execution_end": self._tool_end,
                "message_end": self._message_end,
                "response": self._response_event,
                "agent_end": self._agent_end,
            },
        )

    def _response_event(self, obj: JsonObject) -> list[DriverEvent]:
        if obj.get("command") in {"prompt", "steer"} and obj.get("success") is False:
            return [_failed(text_at(obj, "error") or "Pi refused the prompt.")]
        return []

    def _agent_end(self, obj: JsonObject) -> list[DriverEvent]:
        return [] if obj.get("willRetry") else [TurnDoneEvent()]

    def _session_event(self, obj: JsonObject) -> list[DriverEvent]:
        sid = text_at(obj, "id")
        return [SessionCaptured(sid)] if sid else []

    def _message_update(self, obj: JsonObject) -> list[DriverEvent]:
        ame = as_dict(obj.get("assistantMessageEvent"))
        delta = text_at(ame, "delta") if ame is not None else ""
        if ame is None or not delta:
            return []
        if ame.get("type") == "text_delta":
            self._streamed_text = True
            return [TextEvent(delta)]
        return [ThoughtEvent(delta)] if ame.get("type") == "thinking_delta" else []

    def _tool_start(self, obj: JsonObject) -> list[DriverEvent]:
        cid = text_at(obj, "toolCallId") or self._next_id("pi-call")
        raw_name = text_at(obj, "toolName") or text_at(obj, "tool") or "tool"
        started = self._start_tool(cid, raw_name, obj.get("args"))
        return [started] if started is not None else []

    def _tool_update(self, obj: JsonObject) -> list[DriverEvent]:
        cid = text_at(obj, "toolCallId")
        chunk = text_in(obj.get("partialResult") or obj.get("delta") or obj.get("output"))
        return [ToolDeltaEvent(cid, chunk, "stdout")] if cid and chunk else []

    def _tool_end(self, obj: JsonObject) -> list[DriverEvent]:
        cid = text_at(obj, "toolCallId")
        fb = canonical_tool_name(text_at(obj, "toolName") or text_at(obj, "tool") or "tool")
        raw_out = text_in(obj.get("result") or obj.get("output"))
        return [self._finish_tool(cid, fb, ok=not bool(obj.get("isError")), raw_output=raw_out)]

    def _message_end(self, obj: JsonObject) -> list[DriverEvent]:
        msg = as_dict(obj.get("message"))
        if msg is None or msg.get("role") != "assistant":
            return []
        if err := msg.get("errorMessage"):
            return [_failed(str(err))]
        if not self._streamed_text and (text := text_in(msg.get("content"))):
            self._streamed_text = True
            return [TextEvent(text)]
        return []


def _rpc(method: str, params: JsonObject, req_id: str | None = None) -> JsonObject:
    payload: JsonObject = {"jsonrpc": "2.0", "method": method, "params": params}
    if req_id is not None:
        payload["id"] = req_id
    return payload


def _rpc_error_text(error: object) -> str:
    err_dict = as_dict(error)
    msg = text_at(err_dict, "message") if err_dict is not None else ""
    return msg or (str(error) if error else "ACP harness error.")


def _parse_acp_options(params: JsonObject | None) -> tuple[AcpPermissionOption, ...]:
    raw_opts = as_list(params.get("options")) if params else []
    parsed: list[AcpPermissionOption] = []
    for raw in raw_opts:
        opt = as_dict(raw)
        if opt is None:
            continue
        oid = text_at(opt, "optionId") or text_at(opt, "id")
        if not oid:
            continue
        parsed.append(
            AcpPermissionOption(option_id=oid, kind=text_at(opt, "kind"), name=text_at(opt, "name"))
        )
    return tuple(parsed)


def _select_acp_option(
    options: Sequence[AcpPermissionOption], kinds: tuple[str, ...]
) -> JsonObject:
    chosen = next((opt for kind in kinds for opt in options if opt.kind == kind), None)
    return (
        {"outcome": "selected", "optionId": chosen.option_id}
        if chosen
        else {"outcome": "cancelled"}
    )


def acp_permission_response(
    request_id: object,
    options: Sequence[AcpPermissionOption],
    decision: AcpPermissionDecision,
) -> JsonObject:
    """Build the JSON-RPC 2.0 response payload for an ACP `session/request_permission` request."""
    if decision == "cancelled" or not options:
        outcome: JsonObject = {"outcome": "cancelled"}
    elif decision == "allow_always":
        outcome = _select_acp_option(options, ("allow_always", "allow_once"))
    elif decision == "allow_once":
        outcome = _select_acp_option(options, ("allow_once", "allow_always"))
    else:
        outcome = _select_acp_option(options, ("reject_once", "reject_always"))
    return {"jsonrpc": "2.0", "id": request_id, "result": {"outcome": outcome}}


def acp_mcp_servers_payload(servers: Sequence[AcpMcpServer], caps: JsonObject) -> list[JsonObject]:
    """Map connected Atlas MCP servers onto the ACP `session/new` `mcpServers` schema."""
    mcp_caps = as_dict(caps.get("mcpCapabilities")) or {}
    supports_http = bool(mcp_caps.get("http"))
    supports_sse = bool(mcp_caps.get("sse"))
    seen_names: set[str] = set()
    out: list[JsonObject] = []
    for server in servers:
        name = server.name.strip()
        if not name or name in seen_names:
            continue
        if server.transport == "stdio":
            command = server.command.strip()
            if not command:
                continue
            resolved = command if os.path.isabs(command) else (shutil.which(command) or command)
            seen_names.add(name)
            out.append(
                {
                    "name": name,
                    "command": resolved,
                    "args": list(server.args),
                    "env": [{"name": k, "value": v} for k, v in server.env],
                }
            )
            continue
        url = server.url.strip()
        if not url:
            continue
        headers: list[JsonObject] = [{"name": k, "value": v} for k, v in server.headers]
        if server.transport == "http" and supports_http:
            seen_names.add(name)
            out.append({"type": "http", "name": name, "url": url, "headers": headers})
        elif (
            server.transport == "sse"
            or (server.transport == "http" and url.rstrip("/").endswith("/sse"))
        ) and supports_sse:
            seen_names.add(name)
            out.append({"type": "sse", "name": name, "url": url, "headers": headers})
    return out


class _AcpParser(_BaseParser):
    def __init__(self, cfg: TurnLaunchConfig) -> None:
        super().__init__()
        self._cfg = cfg
        self._session_id: str | None = None
        self._loading = False
        self._outputs: dict[str, str] = {}

    def cancel_messages(self) -> list[JsonObject]:
        return [_rpc("session/cancel", {"sessionId": self._session_id})] if self._session_id else []

    def feed_line(self, line: str) -> list[DriverEvent] | None:
        obj = parse_object(line)
        if obj is None:
            return None
        if "method" in obj and "id" in obj:
            return self._agent_request(obj)
        if obj.get("method") == "session/update":
            return self._session_update(obj)
        return self._rpc_response(obj) if ("method" not in obj and "id" in obj) else []

    def _rpc_response(self, obj: JsonObject) -> list[DriverEvent]:
        req_id = obj.get("id")
        if "error" in obj:
            if req_id == _ACP_MODEL:
                return []
            failed = _failed(_rpc_error_text(obj["error"]))
            resuming = req_id == _ACP_SESS and self._loading
            return [replace(failed, refusal=failed.refusal or "lost") if resuming else failed]
        result = as_dict(obj.get("result")) or {}
        if req_id == _ACP_INIT:
            return [self._open_session(as_dict(result.get("agentCapabilities")) or {})]
        if req_id == _ACP_SESS:
            return self._after_session(result)
        return (
            [TurnDoneEvent(cancelled=text_at(result, "stopReason") == "cancelled")]
            if req_id == _ACP_TURN
            else []
        )

    def _open_session(self, caps: JsonObject) -> DriverEvent:
        """The program's own conversation of the chat, or a new one."""
        base: JsonObject = {
            "cwd": self._cfg.workspace_root,
            "mcpServers": acp_mcp_servers_payload(self._cfg.mcp_servers, caps),
        }
        kept = self._cfg.external_session_id
        if kept is None:
            return StdinWrite(_rpc("session/new", base, _ACP_SESS))
        if not caps.get("loadSession"):
            return TurnDoneEvent(error="It can't load a conversation.", refusal="lost")
        self._loading = True
        return StdinWrite(_rpc("session/load", {"sessionId": kept, **base}, _ACP_SESS))

    def _after_session(self, result: JsonObject) -> list[DriverEvent]:
        sid = text_at(result, "sessionId") or (self._cfg.external_session_id or "")
        if not sid:
            return [TurnDoneEvent(error="ACP harness returned no sessionId.")]
        self._session_id = sid
        out: list[DriverEvent] = [SessionCaptured(sid)]
        if model := (self._cfg.model_override or self._cfg.descriptor.default_model):
            out.append(
                StdinWrite(
                    _rpc("session/set_model", {"sessionId": sid, "modelId": model}, _ACP_MODEL)
                )
            )
        prompt_msg: JsonObject = {
            "sessionId": sid,
            "prompt": [{"type": "text", "text": self._cfg.prompt}],
        }
        out.append(StdinWrite(_rpc("session/prompt", prompt_msg, _ACP_TURN)))
        return out

    def _agent_request(self, obj: JsonObject) -> list[DriverEvent]:
        req_id = obj["id"]
        if obj.get("method") == "session/request_permission":
            return self._permission_request(req_id, obj.get("params"))
        err: JsonObject = {"code": -32601, "message": "Unsupported client method."}
        return [StdinWrite({"jsonrpc": "2.0", "id": req_id, "error": err})]

    def _permission_request(self, req_id: object, raw_params: object) -> list[DriverEvent]:
        params = as_dict(raw_params)
        options = _parse_acp_options(params)
        if not options:
            return [StdinWrite(acp_permission_response(req_id, (), "cancelled"))]
        mode = self._cfg.approval_mode
        if mode == "auto":
            return [StdinWrite(acp_permission_response(req_id, options, "allow_once"))]
        if mode == "plan":
            return [StdinWrite(acp_permission_response(req_id, options, "reject_once"))]
        tc = as_dict(params.get("toolCall")) if params else None
        tc_kind = text_at(tc or {}, "kind").lower()
        tc_title = text_at(tc or {}, "title")
        tc_name = canonical_tool_name(tc_title, tool_kind=tc_kind)
        if tc_kind in _ACP_READONLY_KINDS or tc_name in _ACP_READONLY_TOOLS:
            return [StdinWrite(acp_permission_response(req_id, options, "allow_once"))]
        tc_id = text_at(tc or {}, "toolCallId") or self._next_id("acp-perm")
        tc_args = normalize_tool_arguments(tc_name, (tc or {}).get("rawInput"))
        return [
            PermissionRequestEvent(
                request_id=req_id,
                tool_call_id=tc_id,
                tool_name=tc_name,
                title=tc_title or tc_name,
                tool_kind=tc_kind,
                arguments=tc_args,
                options=options,
            )
        ]

    def _session_update(self, obj: JsonObject) -> list[DriverEvent]:
        # `session/load` plays the old conversation back before it answers; the chat has it already.
        if self._session_id is None:
            return []
        params = as_dict(obj.get("params"))
        update = as_dict(params.get("update")) if params else None
        if update is None:
            return []
        kind = text_at(update, "sessionUpdate") or text_at(update, "type")
        if kind in {"agent_thought_chunk", "agent_message_chunk"}:
            text = text_in(update.get("content") or update.get("text"))
            if not text:
                return []
            return [ThoughtEvent(text) if kind == "agent_thought_chunk" else TextEvent(text)]
        if kind == "tool_call":
            return self._acp_tool_call(update)
        return self._acp_tool_update(update) if kind == "tool_call_update" else []

    def _acp_output(self, update: JsonObject) -> str:
        for key in ("rawOutput", "output", "content"):
            if update.get(key) is not None:
                return text_in(update[key])
        return ""

    def _acp_tool_call(self, update: JsonObject) -> list[DriverEvent]:
        cid = text_at(update, "toolCallId") or self._next_id("acp-call")
        raw_name = text_at(update, "title") or text_at(update, "kind") or "tool"
        started = self._start_tool(
            cid, raw_name, update.get("rawInput"), tool_kind=text_at(update, "kind")
        )
        output = self._acp_output(update)
        self._outputs[cid] = output
        out: list[DriverEvent] = [started] if started is not None else []
        if (status := text_at(update, "status")) in _ACP_TERMINAL:
            self._outputs.pop(cid, None)
            out.append(
                self._finish_tool(cid, raw_name, ok=status == "completed", raw_output=output)
            )
        return out

    def _acp_tool_update(self, update: JsonObject) -> list[DriverEvent]:
        cid = text_at(update, "toolCallId")
        if cid not in self._pending:
            return []
        prev = self._outputs.get(cid, "")
        latest, status = self._acp_output(update), text_at(update, "status")
        out: list[DriverEvent] = []
        if latest and status not in _ACP_TERMINAL:
            delta = latest[len(prev) :] if latest.startswith(prev) else latest
            prev = latest if latest.startswith(prev) else prev + latest
            self._outputs[cid] = prev
            if delta:
                out.append(ToolDeltaEvent(cid, delta, "stdout"))
        elif latest:
            self._outputs[cid] = prev = latest
        if status in _ACP_TERMINAL:
            self._outputs.pop(cid, None)
            out.append(self._finish_tool(cid, "tool", ok=status == "completed", raw_output=prev))
        return out


_CLAUDE_MODES = {
    "plan": ("--permission-mode", "plan"),
    "auto": ("--dangerously-skip-permissions",),
    "ask": ("--permission-mode", "acceptEdits"),
}
# As config, which both `codex exec` and `codex exec resume` take: resume has no `--sandbox`, and
# neither has had `--full-auto` since 0.172.0. `exec` never asks, so Ask and Auto differ in nothing.
_CODEX_SANDBOX = {"plan": "read-only", "auto": "workspace-write", "ask": "workspace-write"}
_ACP_CLIENT_INFO: JsonObject = {
    "protocolVersion": 1,
    "clientCapabilities": {
        "fs": {"readTextFile": False, "writeTextFile": False},
        "terminal": False,
    },
    "clientInfo": {"name": "atlas", "version": "1.0.0"},
}


def _opt(flag: str, value: str | None) -> tuple[str, ...]:
    return (flag, value) if value else ()


def build_driver(cfg: TurnLaunchConfig) -> tuple[LaunchSpec, DriverParser]:
    """Return `(LaunchSpec, DriverParser)` for an external `CodeHarnessDescriptor`."""
    kind = cfg.descriptor.kind
    if kind == "claude_code":
        head = (cfg.binary, "-p", "--output-format", "stream-json", "--verbose")
        tail = (*_opt("--resume", cfg.external_session_id), *_CLAUDE_MODES[cfg.approval_mode])
        more = (*_opt("--model", cfg.model_override), *_opt("--add-dir", cfg.readable))
        argv = (*head, "--include-partial-messages", *tail, *more)
        env = {"DISABLE_AUTOUPDATER": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
        return LaunchSpec(argv=argv, extra_env=env, told=cfg.prompt), _ClaudeCodeParser()
    if kind == "codex":
        sandbox = f'sandbox_mode="{_CODEX_SANDBOX[cfg.approval_mode]}"'
        flags = ("-c", sandbox, *_opt("-m", cfg.model_override))
        pre = (
            (cfg.binary, "exec", "resume", cfg.external_session_id, "--json")
            if cfg.external_session_id
            else (cfg.binary, "exec", "--json", "-C", cfg.workspace_root)
        )
        return LaunchSpec(argv=(*pre, *flags, "-"), told=cfg.prompt), _CodexParser()
    if kind == "pi":
        tools = ("--tools", "read,grep,find,ls") if cfg.approval_mode == "plan" else ()
        opts = (*_opt("--session", cfg.external_session_id), *_opt("--model", cfg.model_override))
        # Use RPC mode over stdin so long handover prompts never hit OS ARG_MAX or appear in argv.
        prompt_cmd: JsonObject = {"id": "p-1", "type": "prompt", "message": cfg.prompt}
        return LaunchSpec(
            argv=(cfg.binary, "--mode", "rpc", *opts, *tools),
            initial_stdin=(prompt_cmd,),
            keep_stdin_open=True,
        ), _PiParser()
    if kind == "acp":
        init = _rpc("initialize", _ACP_CLIENT_INFO, _ACP_INIT)
        spec = LaunchSpec(
            argv=(cfg.binary, *cfg.descriptor.args), initial_stdin=(init,), keep_stdin_open=True
        )
        return spec, _AcpParser(cfg)
    raise ValueError(f"External driver requested for non-external harness {cfg.descriptor.id!r}")
