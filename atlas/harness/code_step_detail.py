"""An Atlas Code step's structured outcome, read from its tool result: the diff an edit made, the
exit code and output of a command, the reviewer's guidance, how many matches a search found. The
API validates it as its CodeStepDetail (one variant per `kind`, each with only its own fields) for
the live tool.complete and session.history alike."""

import json
from collections.abc import Callable
from typing import Any, cast

type JsonObject = dict[str, Any]

# The most of a command's output or a review a step's detail carries; a command keeps its end.
OUTPUT_CHARS = 12_000

_KINDS = {
    "CodeEdit": "edit",
    "CodeWrite": "write",
    "CodeShell": "shell",
    "CodeTerminateJob": "shell",
    "CodeAdvisor": "advisor",
    "CodeRead": "read",
    "CodeGrep": "search",
    "CodeGlob": "search",
    "CodeSymbols": "search",
    "CodeScript": "script",
    "Task": "task",
}


def extract_code_detail(name: str, raw_output: str) -> JsonObject | None:
    """The structured outcome of a call of the Atlas Code tool `name` from its result
    `raw_output`, in the shape of CodeStepDetail's variant for its kind (fields it lacks left out,
    for their defaults); None for any other tool, or a result that isn't a JSON object or lacks
    its kind's fields (an error, a card proposed instead)."""
    kind = _KINDS.get(name)
    if kind is None:
        return None
    parsed = _object(raw_output)
    if parsed is None:
        return None
    fields = {key: value for key, value in _READERS[kind](parsed).items() if value is not None}
    return {"kind": kind, **fields} if fields else None


def _object(raw: str) -> JsonObject | None:
    try:
        parsed: object = json.loads(raw)
    except ValueError:
        return None
    return cast(JsonObject, parsed) if isinstance(parsed, dict) else None


def _text(parsed: JsonObject, key: str) -> str | None:
    value = parsed.get(key)
    return value if isinstance(value, str) else None


def _number(parsed: JsonObject, key: str) -> int | None:
    value = parsed.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _flag(parsed: JsonObject, key: str) -> bool | None:
    value = parsed.get(key)
    return value if isinstance(value, bool) else None


def _head(text: str | None) -> str | None:
    if text is None or len(text) <= OUTPUT_CHARS:
        return text
    return text[: OUTPUT_CHARS - 1] + "…"


def _tail(text: str | None) -> str | None:
    if text is None or len(text) <= OUTPUT_CHARS:
        return text
    return "…" + text[-(OUTPUT_CHARS - 1) :]


def _diagnostics(parsed: JsonObject) -> list[JsonObject] | None:
    raw = parsed.get("diagnostics")
    if not isinstance(raw, list) or not raw:
        return None
    items: list[JsonObject] = []
    for entry in cast(list[object], raw):
        if not isinstance(entry, dict):
            continue
        diag = cast(JsonObject, entry)
        file_path = _text(diag, "file")
        message = _text(diag, "message")
        if file_path is None or message is None:
            continue
        severity = _text(diag, "severity")
        items.append(
            {
                "file": file_path,
                "line": _number(diag, "line") or 1,
                "column": _number(diag, "column") or 1,
                "severity": severity if severity in ("error", "warning") else "error",
                "message": message,
                "source": _text(diag, "source") or "",
            }
        )
    return items or None


def _edit(parsed: JsonObject) -> JsonObject:
    path = _text(parsed, "path")
    if path is None:
        return {}
    return {
        "path": path,
        "diff": _text(parsed, "diff"),
        "added": _number(parsed, "added"),
        "removed": _number(parsed, "removed"),
        "diagnostics": _diagnostics(parsed),
    }


def _write(parsed: JsonObject) -> JsonObject:
    edit = _edit(parsed)
    return {**edit, "created": _flag(parsed, "created")} if edit else {}


def _shell(parsed: JsonObject) -> JsonObject:
    return {
        "exit_code": _number(parsed, "exit_code"),
        "running": _flag(parsed, "running"),
        "job_id": _text(parsed, "job_id"),
        "sandboxed": _flag(parsed, "sandboxed"),
        "timed_out": _flag(parsed, "timed_out"),
        "output": _tail(_text(parsed, "output")),
        "spilled_path": _text(parsed, "spilled_path"),
    }


def _advisor(parsed: JsonObject) -> JsonObject:
    guidance = _head(_text(parsed, "guidance"))
    if guidance is None:
        return {}
    return {
        "output": guidance,
        "advisor_model": _text(parsed, "model"),
        "advisor_effort": _text(parsed, "effort"),
        "advisor_phase": _text(parsed, "phase"),
    }


def _read(parsed: JsonObject) -> JsonObject:
    path = _text(parsed, "path")
    if path is None:
        return {}
    return {"path": path, "spilled_path": _text(parsed, "spilled_path")}


def _search(parsed: JsonObject) -> JsonObject:
    count = _number(parsed, "total_matches")
    if count is None:
        count = _number(parsed, "total_files")
    if count is None:
        count = _number(parsed, "total")
    if count is None:
        return {}
    return {"match_count": count, "spilled_path": _text(parsed, "spilled_path")}


def _script(parsed: JsonObject) -> JsonObject:
    output = _head(_text(parsed, "output"))
    tool_calls = _number(parsed, "tool_calls")
    mutated = _flag(parsed, "mutated")
    timed_out = _flag(parsed, "timed_out")
    if output is None and tool_calls is None and mutated is None and timed_out is None:
        return {}
    return {
        "output": output,
        "tool_calls": tool_calls,
        "mutated": mutated,
        "timed_out": timed_out,
        "spilled_path": _text(parsed, "spilled_path"),
    }


def _task(parsed: JsonObject) -> JsonObject:
    worktree_path = _text(parsed, "worktree_path")
    if not worktree_path:
        return {}
    return {
        "description": _text(parsed, "description"),
        "worktree_path": worktree_path,
        "worktree_branch": _text(parsed, "worktree_branch"),
        "worktree_changed": _flag(parsed, "worktree_changed"),
        "worktree_cleaned": _flag(parsed, "worktree_cleaned"),
        "worktree_summary": _head(_text(parsed, "worktree_summary")),
    }


_READERS: dict[str, Callable[[JsonObject], JsonObject]] = {
    "edit": _edit,
    "write": _write,
    "shell": _shell,
    "advisor": _advisor,
    "read": _read,
    "search": _search,
    "script": _script,
    "task": _task,
}
