"""Sandboxed JavaScript Code Mode executor for Atlas Code.

Runs a user/model-supplied JavaScript snippet inside a `node:vm` context with
`codeGeneration: { strings: false, wasm: false }` and null-prototype host bridges,
communicating with Python over newline-delimited JSON-RPC on stdin/stdout.

Intermediate workspace calls (`read`, `grep`, `glob`, `shell`) run with a high internal
memory ceiling (`_INTERNAL_MAX_CHARS = 2_000_000`) so scripts never see premature
16k/30k truncation; output spilling to `.atlas-code/outputs/script-*.txt` happens once
at the final return boundary.
"""

from __future__ import annotations

import asyncio
import codecs
import contextlib
import json
import os
import shutil
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from atlas import process_families
from atlas.code_hashline import HashlineEdit, format_hashlines
from atlas.code_shell_policy import classify_shell_command
from atlas.tools import code_local_exec
from atlas.tools.code_local_exec import (
    EditRequest,
    GrepOptions,
    SpillLimits,
    WorkspaceBoundaryError,
    resolve_workspace_path,
    resolve_workspace_root,
    spill_if_large,
)
from atlas.tools.code_local_sandbox import build_shell_invocation, scrub_sandbox_env

type JsonObject = dict[str, Any]

_INTERNAL_MAX_CHARS = 2_000_000
_INTERNAL_GREP_MAX_MATCHES = 5_000
_INTERNAL_GLOB_MAX_FILES = 5_000
_MAX_SCRIPT_SECONDS = 240
_STREAM_LIMIT_BYTES = 4 * 1024 * 1024
_SCRIPT_SPILL_LIMITS = SpillLimits(max_chars=16_000, head_chars=8_000, tail_chars=6_000)

# Self-contained Node/Bun runner script. Receives `{"type":"run","code":...}` on stdin,
# runs the code inside a locked-down `node:vm` context, forwards workspace RPC calls over
# stdout, receives JSON responses on stdin, and emits `{"type":"done",...}` when finished.
_RUNNER_JS = r"""
"use strict";
const vm = require("node:vm");
const readline = require("node:readline");

const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
const pending = new Map();
let nextId = 1;
const logs = [];
let started = false;

function send(msg) {
  process.stdout.write(JSON.stringify(msg) + "\n");
}

function hostRpc(method, argsJson, onResolve, onReject) {
  const id = nextId++;
  pending.set(id, { onResolve, onReject });
  let parsedArgs;
  try {
    parsedArgs = JSON.parse(argsJson);
  } catch {
    parsedArgs = [];
  }
  send({ type: "rpc", id, method: String(method), args: parsedArgs });
}
Object.setPrototypeOf(hostRpc, null);

function hostLog(line) {
  const text = String(line);
  logs.push(text);
  send({ type: "log", line: text });
}
Object.setPrototypeOf(hostLog, null);

const BOOTSTRAP = `
(function(rpc, log) {
  "use strict";
  function formatArg(val) {
    if (typeof val === "string") return val;
    if (val === undefined) return "undefined";
    if (val === null) return "null";
    if (typeof val === "object") {
      try { return JSON.stringify(val); } catch { return String(val); }
    }
    return String(val);
  }
  function emitLog(...args) {
    log(args.map(formatArg).join(" "));
  }
  function call(method, args) {
    return new Promise((resolve, reject) => {
      rpc(
        method,
        JSON.stringify(args),
        (resultJson) => {
          try {
            resolve(JSON.parse(resultJson));
          } catch (err) {
            reject(new Error("Failed to parse RPC response: " + String(err)));
          }
        },
        (errorMsg) => {
          reject(new Error(String(errorMsg)));
        }
      );
    });
  }
  const tools = Object.freeze({
    read: (path, opts) => call("read", [path, opts ?? null]),
    grep: (pattern, opts) => call("grep", [pattern, opts ?? null]),
    glob: (pattern, opts) => call("glob", [pattern ?? null, opts ?? null]),
    edit: (path, opts) => call("edit", [path, opts ?? null]),
    write: (path, content) => call("write", [path, content]),
    shell: (command, opts) => call("shell", [command, opts ?? null]),
    gitContext: () => call("gitContext", []),
    webSearch: (query, opts) => call("webSearch", [query, opts ?? null]),
    webFetch: (url) => call("webFetch", [url]),
  });
  return Object.freeze({
    ...tools,
    tools,
    console: Object.freeze({ log: emitLog, info: emitLog, warn: emitLog, error: emitLog }),
  });
})
`;

async function executeCode(code) {
  const sandbox = Object.create(null);
  const ctx = vm.createContext(sandbox, {
    codeGeneration: { strings: false, wasm: false },
  });

  const makeApi = vm.runInContext(BOOTSTRAP, ctx, { filename: "bootstrap.js" });
  const api = makeApi(hostRpc, hostLog);

  const wrappedSource =
    "(async function(read, grep, glob, edit, write, shell, gitContext, " +
    "webSearch, webFetch, tools, console) {\n" +
    '"use strict";\n' +
    code +
    "\n})";
  const fn = vm.runInContext(wrappedSource, ctx, { filename: "code-script.js" });
  const value = await fn(
    api.read, api.grep, api.glob, api.edit, api.write, api.shell,
    api.gitContext, api.webSearch, api.webFetch, api.tools, api.console,
  );

  let serialized = null;
  let hasValue = false;
  if (value !== undefined) {
    hasValue = true;
    if (typeof value === "string") {
      serialized = value;
    } else {
      try {
        serialized = JSON.stringify(value, null, 2);
      } catch {
        serialized = String(value);
      }
    }
  }
  send({ type: "done", ok: true, has_value: hasValue, value: serialized, logs });
}

rl.on("line", (line) => {
  if (!line.trim()) return;
  let msg;
  try {
    msg = JSON.parse(line);
  } catch {
    return;
  }
  if (msg.type === "run" && !started) {
    started = true;
    executeCode(String(msg.code || "")).then(
      () => rl.close(),
      (err) => {
        const message =
          err && typeof err === "object" && "message" in err ? String(err.message) : String(err);
        send({ type: "done", ok: false, error: message, logs });
        rl.close();
      },
    );
    return;
  }
  if (msg.type === "rpc_result") {
    const entry = pending.get(msg.id);
    if (!entry) return;
    pending.delete(msg.id);
    if (msg.ok) {
      entry.onResolve(JSON.stringify(msg.result ?? null));
    } else {
      entry.onReject(String(msg.error || "Unknown error"));
    }
  }
});
"""


def scrubbed_runner_env() -> dict[str, str]:
    """Return a minimal environment for the JS runner with secret keys stripped."""
    return scrub_sandbox_env(os.environ)


@dataclass(frozen=True)
class ScriptWebHandlers:
    """Optional async web search/fetch hooks exposed inside sandboxed Code Mode scripts."""

    search: Callable[[str, int], Awaitable[JsonObject]] | None = None
    fetch: Callable[[str], Awaitable[JsonObject]] | None = None


@dataclass
class _ScriptRunState:
    root: Path
    allow_mutations: bool
    seconds: int
    web_handlers: ScriptWebHandlers | None = None
    on_output: Callable[[str], None] | None = None
    tool_calls: int = 0
    mutated: bool = False
    logs: list[str] = field(default_factory=list[str])


def _emit(state: _ScriptRunState, chunk: str) -> None:
    if state.on_output is None or not chunk:
        return
    with contextlib.suppress(Exception):
        state.on_output(chunk)


def _short_arg(value: object, *, limit: int = 80) -> str:
    if not isinstance(value, str):
        return ""
    compact = " ".join(value.split())
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def _describe_rpc_call(method: str, args: Sequence[object]) -> str:
    if not args:
        return f"{method}()"
    first = _short_arg(args[0])
    return f"{method}({first})" if first else f"{method}()"


def _describe_rpc_result(method: str, result: JsonObject) -> str:
    if method == "read":
        if result.get("binary"):
            return "binary"
        return f"{int(result.get('total_lines') or 0)} lines"
    if method == "grep":
        return f"{int(result.get('total_matches') or 0)} matches"
    if method == "glob":
        return f"{int(result.get('total_files') or 0)} files"
    if method in ("edit", "write"):
        added = int(result.get("added") or 0)
        removed = int(result.get("removed") or 0)
        return f"+{added}/-{removed}"
    if method == "shell":
        if result.get("timed_out"):
            return "timed out"
        return f"exit {result.get('exit_code')}"
    return "done"


def _find_js_runtime() -> str | None:
    return shutil.which("node") or shutil.which("bun")


def _binary_read_result(rel: str, size: int) -> JsonObject:
    return {
        "path": rel,
        "content": f"[binary file: {size} bytes]",
        "total_lines": 0,
        "start_line": 1,
        "end_line": 0,
        "truncated": False,
        "binary": True,
        "spilled_path": None,
    }


def _read_untruncated(root: Path, path: str, opts: JsonObject | None) -> JsonObject:
    start_line = 1
    limit: int | None = None
    if isinstance(opts, dict):
        raw_start = opts.get("start_line")
        if isinstance(raw_start, int) and not isinstance(raw_start, bool) and raw_start >= 1:
            start_line = raw_start
        raw_limit = opts.get("limit")
        if isinstance(raw_limit, int) and not isinstance(raw_limit, bool) and raw_limit >= 1:
            limit = raw_limit

    target, rel = resolve_workspace_path(root, path, must_exist=True)
    if target.is_dir():
        raise IsADirectoryError(f"Path is a directory, not a file: {rel}")

    raw = target.read_bytes()
    if b"\x00" in raw[:8192]:
        return _binary_read_result(rel, len(raw))
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return _binary_read_result(rel, len(raw))

    if decoded == "":
        lines: list[str] = []
    else:
        body = decoded[:-1] if decoded.endswith("\n") else decoded
        lines = [part[:-1] if part.endswith("\r") else part for part in body.split("\n")]

    total_lines = len(lines)
    if total_lines == 0 or start_line > total_lines:
        return {
            "path": rel,
            "content": "",
            "total_lines": total_lines,
            "start_line": start_line,
            "end_line": start_line - 1,
            "truncated": False,
            "binary": False,
            "spilled_path": None,
        }

    end_idx = total_lines if limit is None else min(total_lines, start_line - 1 + limit)
    sliced = lines[start_line - 1 : end_idx]
    formatted = format_hashlines(sliced, start_line=start_line)
    truncated = end_idx < total_lines
    if len(formatted) > _INTERNAL_MAX_CHARS:
        formatted = formatted[:_INTERNAL_MAX_CHARS]
        truncated = True
    end_line = start_line + len(sliced) - 1
    return {
        "path": rel,
        "content": formatted,
        "total_lines": total_lines,
        "start_line": start_line,
        "end_line": end_line,
        "truncated": truncated,
        "binary": False,
        "spilled_path": None,
    }


async def _grep_untruncated(root: Path, pattern: str, opts: JsonObject | None) -> JsonObject:
    if not pattern:
        raise ValueError("pattern is required.")
    raw_opts = opts if isinstance(opts, dict) else {}
    subpath = raw_opts.get("path") if isinstance(raw_opts.get("path"), str) else None
    glob_filter = raw_opts.get("glob") if isinstance(raw_opts.get("glob"), str) else None
    fixed_strings = bool(raw_opts.get("fixed_strings"))
    case_sensitive = raw_opts.get("case_sensitive") is not False
    raw_max = raw_opts.get("max_matches")
    max_matches = (
        max(1, min(raw_max, _INTERNAL_GREP_MAX_MATCHES))
        if isinstance(raw_max, int) and not isinstance(raw_max, bool)
        else _INTERNAL_GREP_MAX_MATCHES
    )

    target, _ = resolve_workspace_path(root, subpath or ".", must_exist=True)
    grep_opts = GrepOptions(
        path=subpath,
        glob=glob_filter,
        fixed_strings=fixed_strings,
        case_sensitive=case_sensitive,
        max_matches=max_matches,
    )

    all_matches = await code_local_exec.grep_matches_raw(root, target, pattern, grep_opts)

    kept: list[JsonObject] = []
    budget = 0
    for item in all_matches[:max_matches]:
        cost = len(str(item["path"])) + len(str(item["text"])) + 16
        if kept and budget + cost > _INTERNAL_MAX_CHARS:
            break
        kept.append(item)
        budget += cost

    return {
        "matches": kept,
        "total_matches": len(all_matches),
        "truncated": len(kept) < len(all_matches),
        "spilled_path": None,
    }


async def _glob_untruncated(
    root: Path,
    pattern_or_opts: object,
    opts: JsonObject | None,
) -> JsonObject:
    pattern: str | None = None
    raw_opts: JsonObject = {}
    if isinstance(pattern_or_opts, dict):
        raw_opts = cast(JsonObject, pattern_or_opts)
        if isinstance(raw_opts.get("pattern"), str):
            pattern = cast(str, raw_opts["pattern"])
    elif isinstance(pattern_or_opts, str):
        pattern = pattern_or_opts or None
        if isinstance(opts, dict):
            raw_opts = opts
    elif isinstance(opts, dict):
        raw_opts = opts

    subpath = raw_opts.get("path") if isinstance(raw_opts.get("path"), str) else None
    raw_limit = raw_opts.get("limit")
    limit = (
        max(1, min(raw_limit, _INTERNAL_GLOB_MAX_FILES))
        if isinstance(raw_limit, int) and not isinstance(raw_limit, bool)
        else 1000
    )
    return await code_local_exec.glob_files(root, pattern=pattern, path=subpath, limit=limit)


def _parse_edit_opts(opts: JsonObject) -> EditRequest:
    raw_edits = opts.get("edits")
    parsed_edits: list[HashlineEdit] = []
    if isinstance(raw_edits, list):
        op_map: dict[object, Literal["replace", "insert_after", "delete"]] = {
            "replace": "replace",
            "insert_after": "insert_after",
            "delete": "delete",
        }
        for item in cast(list[object], raw_edits):
            if not isinstance(item, dict):
                raise ValueError("Each item in edits must be an object.")
            entry = cast(JsonObject, item)
            op = op_map.get(entry.get("op"))
            if op is None:
                raise ValueError(f"Unsupported edit op: {entry.get('op')!r}")
            start_ref = entry.get("start_ref")
            end_ref = entry.get("end_ref")
            content = entry.get("content", "")
            if not isinstance(start_ref, str) or not start_ref.strip():
                raise ValueError("Each hashline edit requires start_ref.")
            if (end_ref is not None and not isinstance(end_ref, str)) or not isinstance(
                content, str
            ):
                raise ValueError("end_ref (when set) and content must be strings.")
            parsed_edits.append(
                HashlineEdit(op=op, start_ref=start_ref, end_ref=end_ref, content=content)
            )
    old_string = opts.get("old_string") if isinstance(opts.get("old_string"), str) else None
    new_string = opts.get("new_string") if isinstance(opts.get("new_string"), str) else None
    replace_all = bool(opts.get("replace_all"))
    return EditRequest(
        edits=parsed_edits,
        old_string=old_string,
        new_string=new_string,
        replace_all=replace_all,
    )


async def _run_shell_untruncated(
    state: _ScriptRunState,
    command: str,
    opts: JsonObject | None,
) -> JsonObject:
    if not command.strip():
        raise ValueError("command is required.")
    classification = classify_shell_command(command)
    if classification.safety == "forbidden":
        raise PermissionError(f"Command refused: {classification.reason}")
    if classification.safety != "read_only" and not state.allow_mutations:
        raise PermissionError(
            f"Mutations are disabled (allow_mutations=false): shell command is not read-only "
            f"({classification.reason})."
        )
    if classification.safety != "read_only":
        state.mutated = True

    raw_opts = opts if isinstance(opts, dict) else {}
    cwd_arg = raw_opts.get("cwd") if isinstance(raw_opts.get("cwd"), str) else None
    raw_sec = raw_opts.get("seconds")
    cmd_seconds = (
        max(1, min(raw_sec, state.seconds))
        if isinstance(raw_sec, int) and not isinstance(raw_sec, bool)
        else state.seconds
    )

    work_dir, _ = resolve_workspace_path(state.root, cwd_arg or ".", must_exist=True)
    if not work_dir.is_dir():
        raise NotADirectoryError(f"cwd is not a directory: {cwd_arg}")

    plan = await asyncio.to_thread(
        build_shell_invocation, state.root, work_dir, command, unsandboxed=False
    )
    proc, family = await process_families.start_async(
        plan.argv,
        cwd=work_dir,
        env=plan.env,
        options=process_families.SpawnOptions(
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        ),
    )
    timed_out = False
    chunks: list[str] = []
    captured_chars = 0
    truncated = False
    decoder = codecs.getincrementaldecoder("utf-8")("replace")

    async def _drain_stdout() -> None:
        nonlocal captured_chars, truncated
        assert proc.stdout is not None
        while True:
            piece = await proc.stdout.read(4096)
            if not piece:
                break
            text_chunk = decoder.decode(piece)
            if not text_chunk:
                continue
            _emit(state, text_chunk)
            if not truncated:
                remaining = _INTERNAL_MAX_CHARS - captured_chars
                if len(text_chunk) > remaining:
                    if remaining > 0:
                        chunks.append(text_chunk[:remaining])
                        captured_chars += remaining
                    truncated = True
                else:
                    chunks.append(text_chunk)
                    captured_chars += len(text_chunk)
        tail = decoder.decode(b"", final=True)
        if tail:
            _emit(state, tail)
            if not truncated:
                remaining = _INTERNAL_MAX_CHARS - captured_chars
                if len(tail) > remaining:
                    if remaining > 0:
                        chunks.append(tail[:remaining])
                    truncated = True
                else:
                    chunks.append(tail)
        await proc.wait()

    try:
        await asyncio.wait_for(_drain_stdout(), timeout=float(cmd_seconds))
    except TimeoutError:
        timed_out = True
        family.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=2.0)
        except TimeoutError:
            family.stop()
            await proc.wait()
    except asyncio.CancelledError:
        family.stop()
        raise
    finally:
        family.stop()

    raw_text = "".join(chunks)
    return {
        "exit_code": proc.returncode,
        "output": raw_text,
        "timed_out": timed_out,
        "truncated": truncated,
        "sandboxed": plan.sandboxed,
        "spilled_path": None,
    }


async def _rpc_read(state: _ScriptRunState, args: list[object]) -> JsonObject:
    if not args or not isinstance(args[0], str):
        raise ValueError("read(path, opts?) requires a string path.")
    opts = cast(JsonObject, args[1]) if len(args) > 1 and isinstance(args[1], dict) else None
    return await asyncio.to_thread(_read_untruncated, state.root, args[0], opts)


async def _rpc_grep(state: _ScriptRunState, args: list[object]) -> JsonObject:
    if not args or not isinstance(args[0], str):
        raise ValueError("grep(pattern, opts?) requires a string pattern.")
    opts = cast(JsonObject, args[1]) if len(args) > 1 and isinstance(args[1], dict) else None
    return await _grep_untruncated(state.root, args[0], opts)


async def _rpc_glob(state: _ScriptRunState, args: list[object]) -> JsonObject:
    first = args[0] if args else None
    opts = cast(JsonObject, args[1]) if len(args) > 1 and isinstance(args[1], dict) else None
    return await _glob_untruncated(state.root, first, opts)


async def _rpc_edit(state: _ScriptRunState, args: list[object]) -> JsonObject:
    if not state.allow_mutations:
        raise PermissionError("Mutations are disabled (allow_mutations=false): edit refused.")
    if len(args) < 2 or not isinstance(args[0], str) or not isinstance(args[1], dict):
        raise ValueError("edit(path, opts) requires a path string and an options object.")
    request = _parse_edit_opts(cast(JsonObject, args[1]))
    result = await asyncio.to_thread(code_local_exec.edit_file, state.root, args[0], request)
    state.mutated = True
    return result


async def _rpc_write(state: _ScriptRunState, args: list[object]) -> JsonObject:
    if not state.allow_mutations:
        raise PermissionError("Mutations are disabled (allow_mutations=false): write refused.")
    if len(args) < 2 or not isinstance(args[0], str) or not isinstance(args[1], str):
        raise ValueError("write(path, content) requires string path and content.")
    result = await asyncio.to_thread(
        code_local_exec.write_file, state.root, args[0], content=args[1]
    )
    state.mutated = True
    return result


async def _rpc_shell(state: _ScriptRunState, args: list[object]) -> JsonObject:
    if not args or not isinstance(args[0], str):
        raise ValueError("shell(command, opts?) requires a command string.")
    opts = cast(JsonObject, args[1]) if len(args) > 1 and isinstance(args[1], dict) else None
    return await _run_shell_untruncated(state, args[0], opts)


async def _rpc_git_context(state: _ScriptRunState, _args: list[object]) -> JsonObject:
    return await code_local_exec.git_context(state.root)


async def _rpc_web_search(state: _ScriptRunState, args: list[object]) -> JsonObject:
    if state.web_handlers is None or state.web_handlers.search is None:
        raise RuntimeError("webSearch is not available in this session.")
    if not args or not isinstance(args[0], str) or not args[0].strip():
        raise ValueError("webSearch(query, opts?) requires a non-empty query string.")
    max_results = 5
    if len(args) > 1:
        raw_opt = args[1]
        raw_max: object
        if isinstance(raw_opt, dict):
            opt_dict = cast(JsonObject, raw_opt)
            raw_max = opt_dict.get("max_results", opt_dict.get("maxResults"))
        else:
            raw_max = raw_opt
        if isinstance(raw_max, int) and not isinstance(raw_max, bool):
            max_results = max(1, min(raw_max, 20))
    return await state.web_handlers.search(args[0], max_results)


async def _rpc_web_fetch(state: _ScriptRunState, args: list[object]) -> JsonObject:
    if state.web_handlers is None or state.web_handlers.fetch is None:
        raise RuntimeError("webFetch is not available in this session.")
    if not args or not isinstance(args[0], str) or not args[0].strip():
        raise ValueError("webFetch(url) requires a non-empty URL string.")
    return await state.web_handlers.fetch(args[0])


_RPC_HANDLERS = {
    "read": _rpc_read,
    "grep": _rpc_grep,
    "glob": _rpc_glob,
    "edit": _rpc_edit,
    "write": _rpc_write,
    "shell": _rpc_shell,
    "gitContext": _rpc_git_context,
    "webSearch": _rpc_web_search,
    "webFetch": _rpc_web_fetch,
}


async def _dispatch_rpc(state: _ScriptRunState, method: str, args: list[object]) -> JsonObject:
    state.tool_calls += 1
    handler = _RPC_HANDLERS.get(method)
    if handler is None:
        raise ValueError(f"Unknown CodeScript workspace binding: {method}")
    return await handler(state, args)


def _combine_output(logs: list[str], *, has_value: bool, value: str | None) -> str:
    parts: list[str] = list(logs)
    if has_value and value is not None:
        parts.append(value)
    return "\n".join(parts)


async def _drive_rpc(
    proc: asyncio.subprocess.Process,
    state: _ScriptRunState,
    code: str,
) -> JsonObject:
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write((json.dumps({"type": "run", "code": code}) + "\n").encode("utf-8"))
    await proc.stdin.drain()

    while True:
        raw_line = await proc.stdout.readline()
        if not raw_line:
            stderr_bytes = await proc.stderr.read() if proc.stderr is not None else b""
            await proc.wait()
            err_text = stderr_bytes.decode("utf-8", errors="replace").strip()
            return {
                "type": "done",
                "ok": False,
                "error": err_text or f"Script runner exited unexpectedly (code {proc.returncode}).",
                "logs": state.logs,
            }
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            msg = cast(JsonObject, json.loads(line))
        except json.JSONDecodeError:
            continue

        msg_type = msg.get("type")
        if msg_type == "done":
            return msg

        if msg_type == "log":
            log_line = str(msg.get("line") or "")
            state.logs.append(log_line)
            _emit(state, f"{log_line}\n")
            continue

        if msg_type == "rpc":
            req_id = msg.get("id")
            method = str(msg.get("method") or "")
            raw_args = msg.get("args")
            args: list[object] = cast(list[object], raw_args) if isinstance(raw_args, list) else []
            label = _describe_rpc_call(method, args)
            _emit(state, f"[script] {label}...\n")
            try:
                result = await _dispatch_rpc(state, method, args)
                _emit(state, f"[script] {label} -> {_describe_rpc_result(method, result)}\n")
                reply: JsonObject = {
                    "type": "rpc_result",
                    "id": req_id,
                    "ok": True,
                    "result": result,
                }
            except Exception as err:  # noqa: BLE001 - surface any binding error to sandboxed script
                _emit(state, f"[script] {label} -> error: {err}\n")
                reply = {"type": "rpc_result", "id": req_id, "ok": False, "error": str(err)}
            proc.stdin.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
            await proc.stdin.drain()


async def run_script(
    workspace: str | Path,
    code: str,
    *,
    allow_mutations: bool = False,
    seconds: int = 60,
    web_handlers: ScriptWebHandlers | None = None,
    on_output: Callable[[str], None] | None = None,
) -> JsonObject:
    """Execute a sandboxed JavaScript Code Mode script against `workspace`."""
    if not code or not code.strip():
        raise ValueError("code is required.")
    root = resolve_workspace_root(workspace)
    clamped_seconds = max(1, min(int(seconds), _MAX_SCRIPT_SECONDS))
    runtime = _find_js_runtime()
    if runtime is None:
        raise RuntimeError(
            "CodeScript requires Node.js (`node`) or Bun (`bun`) on PATH, but neither was found."
        )

    state = _ScriptRunState(
        root=root,
        allow_mutations=allow_mutations,
        seconds=clamped_seconds,
        web_handlers=web_handlers,
        on_output=on_output,
    )
    proc, family = await process_families.start_async(
        [runtime, "-e", _RUNNER_JS],
        cwd=root,
        env=scrubbed_runner_env(),
        options=process_families.SpawnOptions(
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=_STREAM_LIMIT_BYTES,
        ),
    )

    timed_out = False
    done_msg: JsonObject = {}
    try:
        done_msg = await asyncio.wait_for(
            _drive_rpc(proc, state, code),
            timeout=float(clamped_seconds),
        )
    except TimeoutError:
        timed_out = True
        family.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=2.0)
        except TimeoutError:
            family.stop()
            await proc.wait()
    except asyncio.CancelledError:
        family.stop()
        raise
    finally:
        if proc.stdin is not None and not proc.stdin.is_closing():
            proc.stdin.close()
        family.stop()
        if proc.returncode is None:
            with contextlib.suppress(OSError):
                await proc.wait()

    return _finish_script_result(
        root,
        state,
        done_msg,
        timed_out=timed_out,
        seconds=clamped_seconds,
    )


def _finish_script_result(
    root: Path,
    state: _ScriptRunState,
    done_msg: JsonObject,
    *,
    timed_out: bool,
    seconds: int,
) -> JsonObject:
    if timed_out:
        combined = "\n".join(state.logs)
        shown, truncated, spilled_path = spill_if_large(
            root, "script", combined, _SCRIPT_SPILL_LIMITS
        )
        return {
            "ok": False,
            "output": shown,
            "tool_calls": state.tool_calls,
            "mutated": state.mutated,
            "timed_out": True,
            "truncated": truncated,
            "spilled_path": spilled_path,
            "error": f"Script timed out after {seconds}s.",
        }

    raw_logs = done_msg.get("logs")
    logs = (
        [str(item) for item in cast(list[object], raw_logs)]
        if isinstance(raw_logs, list)
        else list(state.logs)
    )
    ok = bool(done_msg.get("ok"))
    has_value = bool(done_msg.get("has_value"))
    value = done_msg.get("value") if isinstance(done_msg.get("value"), str) else None
    error = str(done_msg["error"]) if not ok and done_msg.get("error") is not None else None
    combined = _combine_output(logs, has_value=has_value, value=value)
    shown, truncated, spilled_path = spill_if_large(root, "script", combined, _SCRIPT_SPILL_LIMITS)
    return {
        "ok": ok,
        "output": shown,
        "tool_calls": state.tool_calls,
        "mutated": state.mutated,
        "timed_out": False,
        "truncated": truncated,
        "spilled_path": spilled_path,
        "error": error,
    }


__all__ = [
    "ScriptWebHandlers",
    "WorkspaceBoundaryError",
    "run_script",
    "scrubbed_runner_env",
]
