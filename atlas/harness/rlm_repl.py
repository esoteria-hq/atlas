"""Sandboxed persistent Python REPL for Recursive Language Model (RLM) execution.

The root model writes short Python cells to peek, grep, chunk, aggregate, and stitch externalized
context and tool outputs stored in variables rather than copying bulk text into the prompt. Raw
filesystem, network, subprocess, and credential access are blocked at AST and runtime boundaries;
external capabilities enter only through explicitly injected host callbacks.
"""

import ast
import builtins
import concurrent.futures
import ctypes
import io
import json
import threading
import time
import traceback
from collections.abc import Callable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from types import ModuleType
from typing import Any, cast

# Audited pure-computation stdlib modules that expose zero os/sys/io/builtins references.
ALLOWED_MODULES: frozenset[str] = frozenset(
    {
        "base64",
        "bisect",
        "collections",
        "copy",
        "csv",
        "datetime",
        "decimal",
        "difflib",
        "functools",
        "hashlib",
        "heapq",
        "itertools",
        "json",
        "math",
        "re",
        "textwrap",
        "unicodedata",
        "urllib.parse",
    }
)

_BLOCKED_ATTR_NAMES: frozenset[str] = frozenset(
    {
        "ag_code",
        "ag_frame",
        "cr_code",
        "cr_frame",
        "f_back",
        "f_builtins",
        "f_code",
        "f_globals",
        "f_locals",
        "format",
        "format_map",
        "gi_code",
        "gi_frame",
        "gi_yieldfrom",
        "mro",
        "subclasses",
        "tb_frame",
        "tb_next",
    }
)

_BLOCKED_CALL_NAMES: frozenset[str] = frozenset(
    {
        "BaseException",
        "__import__",
        "breakpoint",
        "compile",
        "delattr",
        "eval",
        "exec",
        "globals",
        "input",
        "locals",
        "memoryview",
        "open",
        "setattr",
        "vars",
    }
)

_SAFE_BUILTIN_NAMES: tuple[str, ...] = (
    "abs",
    "all",
    "any",
    "ascii",
    "bin",
    "bool",
    "bytearray",
    "bytes",
    "callable",
    "chr",
    "complex",
    "dict",
    "divmod",
    "enumerate",
    "filter",
    "float",
    "format",
    "frozenset",
    "hash",
    "hex",
    "int",
    "isinstance",
    "issubclass",
    "iter",
    "len",
    "list",
    "map",
    "max",
    "min",
    "next",
    "oct",
    "ord",
    "pow",
    "range",
    "repr",
    "reversed",
    "round",
    "set",
    "slice",
    "sorted",
    "str",
    "sum",
    "tuple",
    "type",
    "zip",
    # Common exceptions so cells can catch expected parsing or key errors.
    "ArithmeticError",
    "AssertionError",
    "AttributeError",
    "Exception",
    "IndexError",
    "KeyError",
    "LookupError",
    "RuntimeError",
    "StopIteration",
    "TimeoutError",
    "TypeError",
    "ValueError",
    "ZeroDivisionError",
)

_RESERVED_WORKSPACE_KEYS: frozenset[str] = frozenset(
    {
        "__builtins__",
        "__name__",
        "atlas_tool",
        "get_answer",
        "llm_batch",
        "llm_query",
        "memory_read",
        "rlm_query",
        "rolodex_index",
        "rolodex_search",
        "session_count",
        "session_messages",
        "set_answer",
        "variables",
    }
)


class _CellTimeout(BaseException):
    """Private uncatchable timeout injected into a runaway REPL worker thread."""


class RlmSecurityError(ValueError):
    """Raised when generated RLM Python attempts a blocked import or sandbox escape."""


@dataclass(frozen=True)
class RlmCellResult:
    """Bounded outcome of running one Python cell inside an RlmWorkspace."""

    ok: bool
    stdout: str
    full_stdout_chars: int
    truncated: bool
    error: str | None
    variables: dict[str, str]
    answer_set: bool
    elapsed_ms: float


def head_tail_truncate(text: str, max_chars: int) -> tuple[str, bool]:
    """Keep the first 75% (head) and last 25% (tail) of `text` within `max_chars`.

    Preserving the tail keeps tracebacks, totals, and final assertions visible to the model.
    """
    if len(text) <= max_chars:
        return text, False
    if max_chars < 80:
        return text[:max_chars], True
    marker_budget = 48
    usable = max(20, max_chars - marker_budget)
    head_chars = int(usable * 0.75)
    tail_chars = max(1, usable - head_chars)
    omitted = len(text) - head_chars - tail_chars
    marker = f"\n[... {omitted:,} chars omitted ...]\n"
    return f"{text[:head_chars]}{marker}{text[-tail_chars:]}", True


def _check_ast_node(node: ast.AST) -> None:
    if isinstance(node, ast.Import):
        for alias in node.names:
            if not _is_allowed_import(alias.name):
                raise RlmSecurityError(
                    f"Import '{alias.name}' is not allowed in the RLM sandbox. "
                    "Use atlas_tool(...) for external access or pure stdlib modules."
                )
        return
    if isinstance(node, ast.ImportFrom):
        if node.level and node.level > 0:
            raise RlmSecurityError("Relative imports are not allowed in the RLM sandbox.")
        module = node.module or ""
        if not _is_allowed_import(module):
            raise RlmSecurityError(
                f"Import from '{module}' is not allowed in the RLM sandbox. "
                "Use atlas_tool(...) for external access or pure stdlib modules."
            )
        return
    if isinstance(node, ast.Attribute) and (
        node.attr.startswith("_") or node.attr in _BLOCKED_ATTR_NAMES
    ):
        raise RlmSecurityError(f"Attribute access '{node.attr}' is blocked in the RLM sandbox.")
    if isinstance(node, ast.ExceptHandler) and node.type is None:
        raise RlmSecurityError("Bare 'except:' is blocked; catch a specific Exception subclass.")
    if isinstance(node, ast.Name) and node.id in _BLOCKED_CALL_NAMES:
        raise RlmSecurityError(f"Identifier '{node.id}' is blocked in the RLM sandbox.")


def validate_code(code: str) -> ast.Module:
    """Parse and check `code` before execution; raises SyntaxError or RlmSecurityError."""
    tree = ast.parse(code, filename="<rlm_cell>", mode="exec")
    for node in ast.walk(tree):
        _check_ast_node(node)
    return tree


def _is_allowed_import(name: str) -> bool:
    if name in ALLOWED_MODULES:
        return True
    root = name.split(".", 1)[0]
    if root == "urllib":
        return name == "urllib.parse"
    return root in ALLOWED_MODULES


def _safe_import(
    name: str,
    globals_dict: Mapping[str, object] | None = None,
    locals_dict: Mapping[str, object] | None = None,
    fromlist: tuple[str, ...] = (),
    level: int = 0,
) -> ModuleType:
    if level != 0 or not _is_allowed_import(name):
        raise RlmSecurityError(f"Import '{name}' is not allowed in the RLM sandbox.")
    return builtins.__import__(name, globals_dict, locals_dict, fromlist, level)


def _safe_getattr(obj: object, name: object, *default: object) -> object:
    if not isinstance(name, str) or name.startswith("_") or name in _BLOCKED_ATTR_NAMES:
        raise RlmSecurityError(f"Attribute access '{name}' is blocked in the RLM sandbox.")
    if default:
        return getattr(obj, name, default[0])
    return getattr(obj, name)


def _safe_hasattr(obj: object, name: object) -> bool:
    if not isinstance(name, str) or name.startswith("_") or name in _BLOCKED_ATTR_NAMES:
        return False
    return hasattr(obj, name)


def _build_safe_builtins(writer: io.StringIO) -> dict[str, Any]:
    safe: dict[str, Any] = {
        name: getattr(builtins, name) for name in _SAFE_BUILTIN_NAMES if hasattr(builtins, name)
    }

    def _captured_print(*args: object, sep: str = " ", end: str = "\n", **kwargs: Any) -> None:
        target = kwargs.get("file")
        out = target if target is not None else writer
        builtins.print(*args, sep=sep, end=end, file=out)

    safe["print"] = _captured_print
    safe["__import__"] = _safe_import
    safe["getattr"] = _safe_getattr
    safe["hasattr"] = _safe_hasattr
    return safe


def _describe_value(value: Any) -> str:
    kind = type(value).__name__
    if isinstance(value, str):
        lines = value.count("\n") + (1 if value else 0)
        return f"str(len={len(value):,}, lines={lines:,})"
    if isinstance(value, (list, tuple, set, frozenset)):
        seq = cast(list[object] | tuple[object, ...] | set[object] | frozenset[object], value)
        return f"{kind}(len={len(seq):,})"
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        keys = list(mapping.keys())[:5]
        suffix = ", ..." if len(mapping) > 5 else ""
        key_preview = ", ".join(repr(k) for k in keys)
        return f"dict(len={len(mapping):,}, keys=[{key_preview}{suffix}])"
    if isinstance(value, (int, float, bool)) or value is None:
        return repr(value)
    return kind


def _raise_in_thread(thread_id: int | None, exc_type: type[BaseException]) -> None:
    if thread_id is None:
        return
    ctypes.pythonapi.PyThreadState_SetAsyncExc(
        ctypes.c_ulong(thread_id),
        ctypes.py_object(exc_type),
    )


class RlmWorkspace:
    """Persistent sandboxed Python namespace holding offloaded context, tool outputs, and
    intermediate variables for one session (or recursive child RLM)."""

    def __init__(self, *, session_id: str) -> None:
        self.session_id = session_id
        self._exec_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._io_lock = threading.Lock()
        self._io_depth = 0
        self._active_futures: set[concurrent.futures.Future[Any]] = set()
        self._timed_out_event = threading.Event()
        self._out_counter = 0
        self._namespace: dict[str, Any] = {
            "__name__": "__rlm__",
            "ctx": "",
            "context": "",
            "contexts": {},
            "tool_outputs": {},
            "_last_stdout": "",
            "_answer": None,
        }
        self._namespace["set_answer"] = self.set_answer
        self._namespace["get_answer"] = self.get_answer
        self._namespace["variables"] = self.variables

    @contextmanager
    def host_io_wait(self) -> Any:
        """Pause the pure-Python compute timeout while awaiting a host LLM or tool call."""
        with self._io_lock:
            self._io_depth += 1
        try:
            yield
        finally:
            with self._io_lock:
                self._io_depth = max(0, self._io_depth - 1)

    def register_future(self, future: concurrent.futures.Future[Any]) -> None:
        with self._io_lock:
            self._active_futures.add(future)

    def unregister_future(self, future: concurrent.futures.Future[Any]) -> None:
        with self._io_lock:
            self._active_futures.discard(future)

    def cancel_active_futures(self) -> None:
        self._timed_out_event.set()
        with self._io_lock:
            pending = list(self._active_futures)
        for fut in pending:
            fut.cancel()

    def is_cancelled(self) -> bool:
        return self._timed_out_event.is_set()

    def has_context(self, key: str) -> bool:
        with self._state_lock:
            contexts = self._namespace.get("contexts")
            return isinstance(contexts, dict) and key in contexts

    def bind_callbacks(self, callbacks: Mapping[str, Callable[..., Any]]) -> None:
        with self._state_lock:
            for name, fn in callbacks.items():
                self._namespace[name] = fn

    def put_context(self, key: str, value: Any) -> str:
        """Store an offloaded user prompt or context payload as `ctx` / `contexts[key]`."""
        with self._state_lock:
            contexts = self._namespace.setdefault("contexts", {})
            if isinstance(contexts, dict):
                contexts[key] = value
            self._namespace["ctx"] = value
            self._namespace["context"] = value
            return key

    def put_tool_output(self, call_id: str, tool_name: str, raw_output: str) -> tuple[str, Any]:
        """Store an oversized tool result in `tool_outputs[call_id]` and `_out_N`."""
        parsed: Any = raw_output
        try:
            parsed = json.loads(raw_output)
        except (ValueError, TypeError):
            parsed = raw_output
        with self._state_lock:
            self._out_counter += 1
            var_name = f"_out_{self._out_counter}"
            self._namespace[var_name] = parsed
            outputs = self._namespace.setdefault("tool_outputs", {})
            if isinstance(outputs, dict):
                outputs[call_id] = {
                    "var": var_name,
                    "tool": tool_name,
                    "raw_chars": len(raw_output),
                    "data": parsed,
                }
            return var_name, parsed

    def set_answer(self, value: Any) -> str:
        """Store a programmatically stitched final answer in `_answer` for `{{rlm_var:_answer}}`."""
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
        self._namespace["_answer"] = text
        return (
            f"Stored _answer ({len(text):,} chars). "
            "Deliver via SendToUser with '{{rlm_var:_answer}}'."
        )

    def get_answer(self) -> str | None:
        val = self._namespace.get("_answer")
        return val if isinstance(val, str) else None

    def read_var(self, name: str) -> str | None:
        """Read a stored variable as text for `{{rlm_var:<name>}}` expansion."""
        with self._state_lock:
            if name not in self._namespace or name in _RESERVED_WORKSPACE_KEYS:
                return None
            value = self._namespace[name]
            if value is None:
                return None
            if isinstance(value, str):
                return value
            try:
                return json.dumps(value, ensure_ascii=False, indent=2)
            except (TypeError, ValueError):
                return str(value)

    def variables(self) -> dict[str, str]:
        """Compact summary of user-accessible variables currently stored in the REPL."""
        summary: dict[str, str] = {}
        for key, value in self._namespace.items():
            if key in _RESERVED_WORKSPACE_KEYS:
                continue
            if key.startswith("__"):
                continue
            if isinstance(value, ModuleType):
                continue
            if callable(value) and key not in {"_answer"}:
                summary[key] = "function"
                continue
            summary[key] = _describe_value(value)
        return summary

    def _compile_cell(self, code: str) -> Any:
        tree = validate_code(code)
        if tree.body and isinstance(tree.body[-1], ast.Expr):
            expr_value = tree.body[-1].value
            is_print = (
                isinstance(expr_value, ast.Call)
                and isinstance(expr_value.func, ast.Name)
                and expr_value.func.id == "print"
            )
            if not is_print:
                assign = ast.Assign(
                    targets=[ast.Name(id="_last_expr", ctx=ast.Store())],
                    value=expr_value,
                )
                ast.copy_location(assign, tree.body[-1])
                tree.body[-1] = assign
                ast.fix_missing_locations(tree)
        return compile(tree, "<rlm_cell>", "exec")

    def _in_host_io(self) -> bool:
        with self._io_lock:
            return self._io_depth > 0

    def _wait_for_worker(
        self,
        thread: threading.Thread,
        done_event: threading.Event,
        *,
        started: float,
        timeout_seconds: float,
        max_wall_seconds: float,
    ) -> bool:
        compute_spent = 0.0
        last_tick = time.monotonic()  # real clock: a timeout
        while not done_event.wait(timeout=0.05):
            now = time.monotonic()  # real clock: a timeout
            dt = now - last_tick
            last_tick = now
            if not self._in_host_io():
                compute_spent += dt
            if compute_spent >= timeout_seconds or (now - started) >= max_wall_seconds:
                self.cancel_active_futures()
                for _ in range(20):
                    _raise_in_thread(thread.ident, _CellTimeout)
                    if done_event.wait(timeout=0.05):
                        break
                return True
        return False

    def execute(
        self,
        code: str,
        *,
        stdout_max_chars: int = 6_000,
        timeout_seconds: float = 20.0,
        max_wall_seconds: float = 300.0,
    ) -> RlmCellResult:
        """Execute one Python cell in this workspace with AST checks, stdout, and timeout."""
        started = time.monotonic()  # real clock: a measured duration
        try:
            compiled = self._compile_cell(code)
        except (SyntaxError, RlmSecurityError) as error:
            elapsed = (time.monotonic() - started) * 1000.0  # real clock: a measured duration
            return RlmCellResult(
                ok=False,
                stdout="",
                full_stdout_chars=0,
                truncated=False,
                error=f"{type(error).__name__}: {error}",
                variables=self.variables(),
                answer_set=self.get_answer() is not None,
                elapsed_ms=elapsed,
            )

        stdout_buf = io.StringIO()
        error_holder: list[str] = []
        done_event = threading.Event()

        def _worker() -> None:
            try:
                self._namespace["__builtins__"] = _build_safe_builtins(stdout_buf)
                self._namespace.pop("_last_expr", None)
                exec(compiled, self._namespace)
                last_expr = self._namespace.pop("_last_expr", None)
                if last_expr is not None:
                    stdout_buf.write(repr(last_expr) + "\n")
            except (_CellTimeout, TimeoutError):
                error_holder.append(
                    f"TimeoutError: Python cell exceeded {timeout_seconds:g}s compute limit. "
                    "Avoid brute-force loops; slice/filter quickly or delegate semantic work "
                    "with llm_batch(...)."
                )
            except Exception as exc:  # noqa: BLE001 - captures arbitrary model cell exceptions
                tb = traceback.format_exc(limit=6)
                error_holder.append(f"{type(exc).__name__}: {exc}\n{tb.strip()}")
            finally:
                done_event.set()

        with self._exec_lock:
            self._timed_out_event.clear()
            thread = threading.Thread(
                target=_worker, name=f"rlm-cell-{self.session_id[:8]}", daemon=True
            )
            thread.start()
            timed_out = self._wait_for_worker(
                thread,
                done_event,
                started=started,
                timeout_seconds=timeout_seconds,
                max_wall_seconds=max_wall_seconds,
            )
            full_stdout = stdout_buf.getvalue()
            self._namespace["_last_stdout"] = full_stdout
            shown_stdout, truncated = head_tail_truncate(full_stdout, stdout_max_chars)
            elapsed = (time.monotonic() - started) * 1000.0  # real clock: a measured duration
            err_text = error_holder[0] if error_holder else None
            if timed_out and err_text is None:
                err_text = (
                    f"TimeoutError: Python cell exceeded {timeout_seconds:g}s compute limit. "
                    "Avoid brute-force loops; delegate semantic work with llm_batch(...)."
                )
            return RlmCellResult(
                ok=err_text is None,
                stdout=shown_stdout,
                full_stdout_chars=len(full_stdout),
                truncated=truncated,
                error=err_text,
                variables=self.variables(),
                answer_set=self.get_answer() is not None,
                elapsed_ms=elapsed,
            )


_WORKSPACES_LOCK = threading.Lock()
_WORKSPACES: dict[str, RlmWorkspace] = {}


def workspace_for(session_id: str) -> RlmWorkspace:
    """Return or create the in-memory RLM workspace for `session_id`."""
    with _WORKSPACES_LOCK:
        ws = _WORKSPACES.get(session_id)
        if ws is None:
            ws = RlmWorkspace(session_id=session_id)
            _WORKSPACES[session_id] = ws
        return ws


def clear_workspace(session_id: str) -> None:
    """Evict the RLM workspace for `session_id` (used on session delete / Forget)."""
    with _WORKSPACES_LOCK:
        _WORKSPACES.pop(session_id, None)


def clear_all_workspaces() -> None:
    """Evict all in-memory RLM workspaces (used in tests and full profile wipe)."""
    with _WORKSPACES_LOCK:
        _WORKSPACES.clear()
