"""Live progress formatting and bounded stdout streaming helpers for `CodeScript`."""

from __future__ import annotations

import asyncio
import codecs
import contextlib
from collections.abc import Callable, Sequence
from typing import Any

type JsonObject = dict[str, Any]
type OutputCallback = Callable[[str], None]

# Self-contained Node/Bun runner script. Receives `{"type":"run","code":...}` on stdin,
# runs the code inside a locked-down `node:vm` context, forwards workspace RPC calls and live
# console logs over stdout, receives JSON responses on stdin, and emits `{"type":"done",...}`.
RUNNER_JS = r"""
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


def emit_progress(callback: OutputCallback | None, chunk: str) -> None:
    """Deliver a live progress chunk without letting callback failures abort script execution."""
    if callback is None or not chunk:
        return
    with contextlib.suppress(Exception):
        callback(chunk)


def _short_arg(value: object, *, limit: int = 80) -> str:
    if not isinstance(value, str):
        return ""
    compact = " ".join(value.split())
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def describe_rpc_call(method: str, args: Sequence[object]) -> str:
    """Format a compact single-line label for a nested `tools.*` RPC invocation."""
    first = _short_arg(args[0]) if args else ""
    return f"{method}({first})" if first else f"{method}()"


def _format_read_summary(result: JsonObject) -> str:
    return "binary" if result.get("binary") else f"{int(result.get('total_lines') or 0)} lines"


def _format_grep_summary(result: JsonObject) -> str:
    return f"{int(result.get('total_matches') or 0)} matches"


def _format_glob_summary(result: JsonObject) -> str:
    return f"{int(result.get('total_files') or 0)} files"


def _format_mutation_summary(result: JsonObject) -> str:
    return f"+{int(result.get('added') or 0)}/-{int(result.get('removed') or 0)}"


def _format_shell_summary(result: JsonObject) -> str:
    return "timed out" if result.get("timed_out") else f"exit {result.get('exit_code')}"


_RESULT_FORMATTERS: dict[str, Callable[[JsonObject], str]] = {
    "read": _format_read_summary,
    "grep": _format_grep_summary,
    "glob": _format_glob_summary,
    "edit": _format_mutation_summary,
    "write": _format_mutation_summary,
    "shell": _format_shell_summary,
}


def describe_rpc_result(method: str, result: JsonObject) -> str:
    """Format a compact single-line completion summary for a nested `tools.*` RPC result."""
    formatter = _RESULT_FORMATTERS.get(method)
    return formatter(result) if formatter is not None else "done"


class BoundedTextCapture:
    """Accumulates decoded text chunks up to `max_chars` while forwarding every chunk live."""

    def __init__(self, *, max_chars: int, on_output: OutputCallback | None) -> None:
        self._max_chars = max_chars
        self._on_output = on_output
        self._chunks: list[str] = []
        self._chars = 0
        self.truncated = False

    def append(self, text: str) -> None:
        if not text:
            return
        emit_progress(self._on_output, text)
        if self.truncated:
            return
        remaining = self._max_chars - self._chars
        if len(text) > remaining:
            if remaining > 0:
                self._chunks.append(text[:remaining])
                self._chars += remaining
            self.truncated = True
            return
        self._chunks.append(text)
        self._chars += len(text)

    def text(self) -> str:
        return "".join(self._chunks)


async def drain_stream_bounded(
    stream: asyncio.StreamReader,
    *,
    max_chars: int,
    on_output: OutputCallback | None,
) -> tuple[str, bool]:
    """Read UTF-8 text from `stream` incrementally, emitting live chunks and capping memory."""
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    capture = BoundedTextCapture(max_chars=max_chars, on_output=on_output)
    while piece := await stream.read(4096):
        capture.append(decoder.decode(piece))
    capture.append(decoder.decode(b"", final=True))
    return capture.text(), capture.truncated
