"""Live progress, read/edit option parsing, and bounded streaming for CodeScript."""

from __future__ import annotations

import asyncio
import codecs
import contextlib
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal, cast

from atlas.code_hashline import HashlineEdit, format_hashlines
from atlas.tools.code_local_exec import EditRequest, resolve_workspace_path

type JsonObject = dict[str, Any]
type OutputCallback = Callable[[str], None]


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


def read_untruncated(
    root: Path,
    path: str,
    opts: JsonObject | None,
    *,
    max_chars: int,
) -> JsonObject:
    """Read a workspace file with hashlines up to `max_chars` without premature tool truncation."""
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
    if len(formatted) > max_chars:
        formatted = formatted[:max_chars]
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


def parse_edit_opts(opts: JsonObject) -> EditRequest:
    """Validate and parse JS `tools.edit(path, opts)` arguments into an `EditRequest`."""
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
