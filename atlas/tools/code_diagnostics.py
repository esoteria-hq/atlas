"""Fast, best-effort single-file diagnostics run right after `CodeEdit` and `CodeWrite`.

Each check is strictly bounded (`<= 2.0s`, `<= 20` diagnostics) and never fails an edit if a
file is unreadable, a linter is absent, or a subprocess times out.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, cast

import yaml

from atlas import paths

type JsonObject = dict[str, Any]
type DiagnosticSeverity = Literal["error", "warning"]

_MAX_DIAGNOSTICS = 20
_MAX_TIMEOUT_SECONDS = 2.0
_RUFF_ERROR_PREFIXES: tuple[str, ...] = ("E", "F", "PLE")
_NODE_LINE_RE = re.compile(r":(\d+)\s*$")


def _make_diagnostic(
    rel_file: str,
    message: str,
    source: str,
    *,
    pos: tuple[int, int] = (1, 1),
    severity: DiagnosticSeverity = "error",
) -> JsonObject:
    return {
        "file": rel_file,
        "line": max(1, int(pos[0])),
        "column": max(1, int(pos[1])),
        "severity": severity,
        "message": message.strip() or "Diagnostic reported",
        "source": source,
    }


def _read_utf8(target: Path) -> str | None:
    try:
        return target.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _parse_ruff_items(raw_out: str, rel_file: str) -> list[JsonObject]:
    try:
        parsed: object = json.loads(raw_out)
    except ValueError:
        return []
    if not isinstance(parsed, list):
        return []
    diagnostics: list[JsonObject] = []
    for item in cast(list[object], parsed):
        if len(diagnostics) >= _MAX_DIAGNOSTICS:
            break
        if not isinstance(item, dict):
            continue
        entry = cast(JsonObject, item)
        msg = str(entry.get("message") or "").strip()
        if not msg:
            continue
        raw_loc = entry.get("location")
        loc = cast(JsonObject, raw_loc) if isinstance(raw_loc, dict) else {}
        raw_row, raw_col = loc.get("row"), loc.get("column")
        row = raw_row if isinstance(raw_row, int) and not isinstance(raw_row, bool) else 1
        col = raw_col if isinstance(raw_col, int) and not isinstance(raw_col, bool) else 1
        code = str(entry.get("code") or "").strip()
        full_msg = f"[{code}] {msg}" if code else msg
        severity: DiagnosticSeverity = (
            "error" if code.startswith(_RUFF_ERROR_PREFIXES) else "warning"
        )
        diagnostics.append(
            _make_diagnostic(rel_file, full_msg, "ruff", pos=(row, col), severity=severity)
        )
    return diagnostics


def _run_ruff(root: Path, target: Path, rel_file: str, timeout: float) -> list[JsonObject]:
    ruff_bin = shutil.which("ruff")
    if ruff_bin is None:
        return []
    try:
        completed = subprocess.run(
            [ruff_bin, "check", "--output-format", "json", "--no-fix", "--quiet", str(target)],
            cwd=str(root),
            env=paths.program_environment(),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    raw_out = completed.stdout.strip()
    return _parse_ruff_items(raw_out, rel_file) if raw_out else []


def _check_python(root: Path, target: Path, rel_file: str, timeout: float) -> list[JsonObject]:
    source = _read_utf8(target)
    if source is None:
        return []
    try:
        ast.parse(source, filename=rel_file)
    except SyntaxError as err:
        return [
            _make_diagnostic(
                rel_file,
                err.msg or str(err),
                "python-ast",
                pos=(err.lineno or 1, err.offset or 1),
            )
        ]
    return _run_ruff(root, target, rel_file, timeout)


def _check_json(target: Path, rel_file: str) -> list[JsonObject]:
    source = _read_utf8(target)
    if source is None:
        return []
    try:
        json.loads(source)
    except json.JSONDecodeError as err:
        return [_make_diagnostic(rel_file, err.msg, "json", pos=(err.lineno, err.colno))]
    return []


def _check_yaml(target: Path, rel_file: str) -> list[JsonObject]:
    source = _read_utf8(target)
    if source is None:
        return []
    try:
        yaml.safe_load(source)
    except yaml.YAMLError as err:
        line, column = 1, 1
        mark = getattr(err, "problem_mark", None)
        if mark is not None:
            mark_line, mark_col = getattr(mark, "line", None), getattr(mark, "column", None)
            if isinstance(mark_line, int):
                line = mark_line + 1
            if isinstance(mark_col, int):
                column = mark_col + 1
        problem = getattr(err, "problem", None)
        message = str(problem) if isinstance(problem, str) and problem.strip() else str(err)
        return [_make_diagnostic(rel_file, message, "yaml", pos=(line, column))]
    return []


def _parse_node_check_stderr(stderr: str) -> tuple[int, int, str]:
    lines = [line.rstrip("\r") for line in stderr.splitlines()]
    line_num = 1
    col_num = 1
    message = ""

    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            continue
        if line_num == 1:
            match = _NODE_LINE_RE.search(stripped)
            if match is not None:
                line_num = int(match.group(1))
                continue
        if stripped == "^" or (set(stripped) == {"^"} and "^" in raw):
            col_num = raw.index("^") + 1
            continue
        if stripped.startswith("SyntaxError:"):
            message = stripped
            break

    if not message:
        for raw in lines:
            stripped = raw.strip()
            if stripped and not _NODE_LINE_RE.search(stripped) and stripped != "^":
                message = stripped
                break
    return line_num, col_num, message or "JavaScript syntax error"


def _check_node(root: Path, target: Path, rel_file: str, timeout: float) -> list[JsonObject]:
    node_bin = shutil.which("node")
    if node_bin is None:
        return []
    try:
        completed = subprocess.run(
            [node_bin, "--check", str(target)],
            cwd=str(root),
            env=paths.program_environment(),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if completed.returncode == 0:
        return []
    line_num, col_num, message = _parse_node_check_stderr(completed.stderr)
    return [_make_diagnostic(rel_file, message, "node", pos=(line_num, col_num))]


def collect_file_diagnostics(
    root: Path,
    target: Path,
    *,
    timeout_seconds: float = _MAX_TIMEOUT_SECONDS,
) -> list[JsonObject]:
    """Run fast, best-effort single-file checks on `target` inside `root`."""
    if not target.is_file():
        return []
    try:
        rel_file = target.resolve(strict=False).relative_to(root.resolve(strict=False)).as_posix()
    except ValueError:
        rel_file = target.name

    timeout = min(max(float(timeout_seconds), 0.1), _MAX_TIMEOUT_SECONDS)
    suffix = target.suffix.lower()

    if suffix == ".py":
        results = _check_python(root, target, rel_file, timeout)
    elif suffix == ".json":
        results = _check_json(target, rel_file)
    elif suffix in (".yaml", ".yml"):
        results = _check_yaml(target, rel_file)
    elif suffix in (".js", ".mjs", ".cjs"):
        results = _check_node(root, target, rel_file, timeout)
    else:
        return []

    return results[:_MAX_DIAGNOSTICS]


def format_diagnostics_for_model(diagnostics: Sequence[Mapping[str, Any]]) -> str:
    """Format diagnostics as a compact multi-line block for the model, or `""` when empty."""
    if not diagnostics:
        return ""
    lines = [f"Diagnostics ({len(diagnostics)}):"]
    for diag in diagnostics[:_MAX_DIAGNOSTICS]:
        severity = str(diag.get("severity") or "error")
        rel_file = str(diag.get("file") or "")
        line = diag.get("line", 1)
        column = diag.get("column", 1)
        source = str(diag.get("source") or "").strip()
        message = str(diag.get("message") or "").strip()
        source_part = f" ({source})" if source else ""
        lines.append(f"- [{severity}] {rel_file}:{line}:{column}{source_part}: {message}")
    return "\n".join(lines)
