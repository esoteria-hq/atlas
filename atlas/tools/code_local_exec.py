"""Engine-local workspace file, search, and git executor for Atlas Code.

All file operations enforce strict workspace root boundaries (including symlink escape rejection),
spill oversized outputs under `.atlas-code/outputs/`, and avoid real-clock reads (`TID251`).
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import fnmatch
import io
import json
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath
from typing import Any, Literal, cast

from atlas import paths, pictures
from atlas.code_hashline import (
    HashlineEdit,
    apply_exact_edit,
    apply_hashline_edits,
    changed_hashline_windows,
    format_hashlines,
    line_hash,
    unified_diff,
)
from atlas.tools.code_checkpoints import wait_for_checkpoint
from atlas.tools.code_diagnostics import collect_file_diagnostics

type JsonObject = dict[str, Any]
type MediaReadKind = Literal["text", "image", "pdf"]

DEFAULT_READ_LINES = 250
MAX_READ_LINES = 2000
DEFAULT_SPILL_CHARS = 16_000
READ_SPILL_CHARS = 32_000
MAX_MEDIA_READ_BYTES = 20 * 1024 * 1024
SEARCH_TIMEOUT_S = 30.0
GIT_TIMEOUT_S = 5.0
IMAGE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})
PDF_EXTENSION = ".pdf"
_SPILL_HEAD_CHARS = 8_000
_SPILL_TAIL_CHARS = 6_000
_MAX_INSTRUCTION_BYTES = 16 * 1024
_INSTRUCTION_CANDIDATES: tuple[str, ...] = ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md")
_WALK_SKIP_DIRS: frozenset[str] = frozenset(
    {".git", ".atlas-code", "node_modules", "__pycache__", ".venv", "venv"}
)
_SAFE_PREFIX_RE = re.compile(r"[^a-z0-9_-]+")

# Lean Atlas Code toolset: repo-scoped coding tools, advisor, MCP apps, user questions,
# subagents, skills, todos, and web.
CODE_TOOLSET: tuple[str, ...] = (
    "CodeRead",
    "CodeEdit",
    "CodeWrite",
    "CodeGrep",
    "CodeGlob",
    "CodeSymbols",
    "CodeShell",
    "CodeTerminateJob",
    "CodeScript",
    "CodeSkill",
    "CodeAdvisor",
    "AskUserQuestion",
    "SearchAppActions",
    "RunAppAction",
    "Task",
    "CheckSubagent",
    "MessageSubagent",
    "StopSubagent",
    "Skill",
    "TodoWrite",
    "WebSearch",
    "WebFetch",
)


class WorkspaceBoundaryError(ValueError):
    """Raised when a path resolves outside the bound workspace root or root is invalid."""


@dataclass(frozen=True)
class SpillLimits:
    """Character thresholds controlling output spilling to `.atlas-code/outputs/`."""

    max_chars: int = DEFAULT_SPILL_CHARS
    head_chars: int = _SPILL_HEAD_CHARS
    tail_chars: int = _SPILL_TAIL_CHARS


@dataclass(frozen=True)
class EditRequest:
    """Parameters for a hashline or exact-string edit in `edit_file`."""

    edits: Sequence[HashlineEdit] = ()
    old_string: str | None = None
    new_string: str | None = None
    replace_all: bool = False


@dataclass(frozen=True)
class GrepOptions:
    """Filtering and capping options for `grep_files`."""

    path: str | None = None
    glob: str | None = None
    fixed_strings: bool = False
    case_sensitive: bool = True
    max_matches: int = 100


def resolve_workspace_root(workspace: str | Path) -> Path:
    """Resolve and validate that `workspace` exists and is a directory."""
    root = paths.expand_user_path(workspace).resolve()
    if not root.exists() or not root.is_dir():
        raise WorkspaceBoundaryError(
            f"Workspace root does not exist or is not a directory: {workspace}"
        )
    return root


def resolve_workspace_path(
    workspace: str | Path,
    raw_path: str,
    *,
    must_exist: bool = False,
) -> tuple[Path, str]:
    """Resolve `raw_path` strictly inside `workspace`, refusing traversal and symlink escapes."""
    root = resolve_workspace_root(workspace)
    candidate_raw = Path(raw_path)
    candidate = candidate_raw if candidate_raw.is_absolute() else root / candidate_raw

    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(root):
        raise WorkspaceBoundaryError(f"Path escapes workspace root: {raw_path}")
    if must_exist and not resolved.exists():
        raise FileNotFoundError(f"Path does not exist in workspace: {raw_path}")
    rel = resolved.relative_to(root).as_posix()
    return resolved, rel


def spill_if_large(
    workspace_root: Path,
    prefix: str,
    text: str,
    limits: SpillLimits | None = None,
) -> tuple[str, bool, str | None]:
    """Spill oversized output to `<workspace>/.atlas-code/outputs/<prefix>-<id>.txt`."""
    bounds = limits or SpillLimits()
    if len(text) <= bounds.max_chars:
        return text, False, None
    safe_prefix = _SAFE_PREFIX_RE.sub("-", prefix.lower()).strip("-") or "output"
    out_dir = workspace_root / ".atlas-code" / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{safe_prefix}-{uuid.uuid4().hex[:12]}.txt"
    out_path.write_text(text, encoding="utf-8")
    rel_path = out_path.relative_to(workspace_root).as_posix()

    omitted = len(text) - bounds.head_chars - bounds.tail_chars
    if omitted > 0:
        bounded = (
            f"{text[: bounds.head_chars]}\n\n"
            f"... [truncated {omitted:,} chars; full output written to {rel_path}] ...\n\n"
            f"{text[-bounds.tail_chars :]}"
        )
    else:
        bounded = text[: bounds.max_chars]
    return bounded, True, rel_path


def _split_lines(text: str) -> list[str]:
    if text == "":
        return []
    body = text[:-1] if text.endswith("\n") else text
    return [part[:-1] if part.endswith("\r") else part for part in body.split("\n")]


def _atomic_write_text(target: Path, content: str) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".atlas-tmp-", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(tmp_path, target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def classify_read_kind(path: str) -> MediaReadKind:
    """Classify a workspace file path as `image`, `pdf`, or `text` by its suffix."""
    ext = PurePosixPath(path).suffix.lower()
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext == PDF_EXTENSION:
        return "pdf"
    return "text"


def effective_media_limit() -> int:
    """Safe maximum byte size for workspace image and PDF reads."""
    from atlas import config

    configured = int(config.file_reading_settings().input_mb * 1024 * 1024)
    return min(MAX_MEDIA_READ_BYTES, configured) if configured > 0 else MAX_MEDIA_READ_BYTES


def read_workspace_bytes(
    workspace: str | Path,
    path: str,
    *,
    max_bytes: int | None = None,
) -> tuple[Path, str, bytes]:
    """Read raw bytes of a workspace file while enforcing root boundaries and a byte size cap."""
    root = resolve_workspace_root(workspace)
    target, rel = resolve_workspace_path(root, path, must_exist=True)
    if target.is_dir():
        raise IsADirectoryError(f"Path is a directory, not a file: {rel}")
    limit_bytes = effective_media_limit() if max_bytes is None else max_bytes
    size = target.stat().st_size
    if size > limit_bytes:
        raise ValueError(
            f"File exceeds the safe read limit ({size:,} bytes > {limit_bytes:,} bytes): {rel}"
        )
    return root, rel, target.read_bytes()


def format_text_slice(
    root: Path | None,
    rel: str,
    decoded: str,
    *,
    start_line: int,
    limit: int,
) -> JsonObject:
    """Format a bounded `<line>:<hash>|<text>` slice, spilling to disk when `root` is local."""
    capped_limit = max(1, min(limit, MAX_READ_LINES))
    lines = _split_lines(decoded)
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

    sliced = lines[start_line - 1 : start_line - 1 + capped_limit]
    formatted = format_hashlines(sliced, start_line=start_line)
    if root is not None:
        shown, spilled, spilled_path = spill_if_large(
            root, "read", formatted, SpillLimits(READ_SPILL_CHARS, 16_000, 12_000)
        )
    elif len(formatted) > READ_SPILL_CHARS:
        omitted = len(formatted) - 16_000 - 12_000
        shown = (
            f"{formatted[:16_000]}\n\n"
            f"... [truncated {omitted:,} chars] ...\n\n"
            f"{formatted[-12_000:]}"
        )
        spilled, spilled_path = True, None
    else:
        shown, spilled, spilled_path = formatted, False, None
    end_line = start_line + len(sliced) - 1
    return {
        "path": rel,
        "content": shown,
        "total_lines": total_lines,
        "start_line": start_line,
        "end_line": end_line,
        "truncated": end_line < total_lines or spilled,
        "binary": False,
        "spilled_path": spilled_path,
    }


def _binary_read_result(rel: str, byte_len: int) -> JsonObject:
    return {
        "path": rel,
        "content": f"[binary file: {byte_len} bytes]",
        "total_lines": 0,
        "start_line": 1,
        "end_line": 0,
        "truncated": False,
        "binary": True,
        "spilled_path": None,
    }


def read_file(
    workspace: str | Path,
    path: str,
    *,
    start_line: int = 1,
    limit: int = DEFAULT_READ_LINES,
) -> JsonObject:
    """Read a workspace file slice formatted with `<line>:<hash>|<text>` anchors."""
    if start_line < 1:
        raise ValueError(f"start_line must be >= 1, got {start_line}")
    root = resolve_workspace_root(workspace)
    target, rel = resolve_workspace_path(root, path, must_exist=True)
    if target.is_dir():
        raise IsADirectoryError(f"Path is a directory, not a file: {rel}")

    kind = classify_read_kind(rel)
    if kind == "pdf":
        _, _, raw = read_workspace_bytes(root, rel)
        if not raw.startswith(b"%PDF-"):
            raise ValueError(f"File bytes do not match application/pdf: {rel}")
        return {
            "path": rel,
            "content": f"data:application/pdf;base64,{base64.b64encode(raw).decode('ascii')}",
            "total_lines": 0,
            "start_line": 1,
            "end_line": 0,
            "truncated": False,
            "binary": True,
            "spilled_path": None,
        }
    if kind == "image":
        _, _, raw = read_workspace_bytes(root, rel)
        prepared = pictures.for_model(raw)
        return {
            "path": rel,
            "content": f"data:{prepared.media_type};base64,{prepared.data}",
            "total_lines": 0,
            "start_line": 1,
            "end_line": 0,
            "truncated": False,
            "binary": True,
            "spilled_path": None,
        }

    raw = target.read_bytes()
    if b"\x00" in raw[:8192]:
        return _binary_read_result(rel, len(raw))
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return _binary_read_result(rel, len(raw))

    return format_text_slice(root, rel, decoded, start_line=start_line, limit=limit)


def edit_file(workspace: str | Path, path: str, request: EditRequest) -> JsonObject:
    """Apply hashline-anchored or exact-match edits atomically inside `workspace`."""
    wait_for_checkpoint()
    root = resolve_workspace_root(workspace)
    target, rel = resolve_workspace_path(root, path, must_exist=True)
    if target.is_dir():
        raise IsADirectoryError(f"Path is a directory, not a file: {rel}")
    before = target.read_text(encoding="utf-8")

    if request.edits:
        after = apply_hashline_edits(before, request.edits)
        strategy = "hashline"
    elif request.old_string is not None and request.new_string is not None:
        after = apply_exact_edit(
            before, request.old_string, request.new_string, replace_all=request.replace_all
        )
        strategy = "exact"
    else:
        raise ValueError("Provide either hashline `edits` or both `old_string` and `new_string`.")

    _atomic_write_text(target, after)
    diff_text, added, removed = unified_diff(rel, before, after)
    diagnostics = collect_file_diagnostics(root, target)
    updated_lines = changed_hashline_windows(before, after)
    result: JsonObject = {
        "path": rel,
        "diff": diff_text,
        "added": added,
        "removed": removed,
        "strategy": strategy,
        "diagnostics": diagnostics,
    }
    if updated_lines and len(updated_lines) <= 4_000:
        result["updated_lines"] = updated_lines
    return result


def write_file(workspace: str | Path, path: str, *, content: str) -> JsonObject:
    """Create or overwrite a workspace file atomically, creating missing parent directories."""
    wait_for_checkpoint()
    root = resolve_workspace_root(workspace)
    target, rel = resolve_workspace_path(root, path, must_exist=False)
    if target.exists() and target.is_dir():
        raise IsADirectoryError(f"Path is a directory, not a file: {rel}")
    created = not target.exists()
    before = "" if created else target.read_text(encoding="utf-8")
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.parent.resolve().is_relative_to(root):
        raise WorkspaceBoundaryError(f"Parent directory escapes workspace root: {path}")
    _atomic_write_text(target, content)
    if created:
        diff_text, added, removed = "", len(content.splitlines()), 0
    else:
        diff_text, added, removed = unified_diff(rel, before, content)
    diagnostics = collect_file_diagnostics(root, target)
    return {
        "path": rel,
        "diff": diff_text,
        "added": added,
        "removed": removed,
        "created": created,
        "diagnostics": diagnostics,
    }


def _glob_matches(rel_posix: str, pattern: str) -> bool:
    if fnmatch.fnmatch(rel_posix, pattern):
        return True
    if "/" not in pattern and fnmatch.fnmatch(PurePosixPath(rel_posix).name, pattern):
        return True
    if pattern.startswith("**/") and fnmatch.fnmatch(rel_posix, pattern[3:]):
        return True
    return PurePosixPath(rel_posix).match(pattern)


def _cap_grep_matches(
    root: Path, all_matches: list[JsonObject], max_matches: int
) -> tuple[list[JsonObject], bool, str | None]:
    truncated = len(all_matches) > max_matches
    shown = all_matches[:max_matches]
    rendered = "\n".join(f"{m['path']}:{m['line']}:{m['hash']}|{m['text']}" for m in all_matches)
    if not truncated and len(rendered) <= DEFAULT_SPILL_CHARS:
        return shown, False, None
    limits = SpillLimits(max_chars=0 if truncated else DEFAULT_SPILL_CHARS)
    _, spilled, spilled_path = spill_if_large(root, "grep", rendered, limits)
    if len(rendered) <= DEFAULT_SPILL_CHARS:
        return shown, truncated or spilled, spilled_path

    kept: list[JsonObject] = []
    budget = 0
    for item in shown:
        line_len = len(str(item["text"])) + len(str(item["path"])) + 16
        if kept and budget + line_len > DEFAULT_SPILL_CHARS:
            truncated = True
            break
        kept.append(item)
        budget += line_len
    return kept, truncated or spilled, spilled_path


async def grep_files(
    workspace: str | Path,
    pattern: str,
    options: GrepOptions | None = None,
) -> JsonObject:
    """Search workspace files with `rg --json` or pure-Python fallback, spilling large output."""
    opts = options or GrepOptions()
    root = resolve_workspace_root(workspace)
    target, _ = resolve_workspace_path(root, opts.path or ".", must_exist=True)
    capped = max(1, min(opts.max_matches, 500))

    rg_bin = shutil.which("rg")
    if rg_bin is not None:
        all_matches = await _grep_with_rg(rg_bin, root, target, pattern, opts)
    else:
        all_matches = await asyncio.to_thread(_grep_python, root, target, pattern, opts)

    shown, truncated, spilled_path = await asyncio.to_thread(
        _cap_grep_matches, root, all_matches, capped
    )
    return {
        "matches": shown,
        "total_matches": len(all_matches),
        "truncated": truncated,
        "spilled_path": spilled_path,
    }


async def run_rg(cmd: Sequence[str], root: Path) -> tuple[int | None, bytes, bytes]:
    """Run ripgrep in `root` for its exit code, output and errors; stopping the search or
    `SEARCH_TIMEOUT_S` running out (a TimeoutError) ends it."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=str(root),
        env=paths.program_environment(),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=SEARCH_TIMEOUT_S)
    finally:
        await _end_process(proc)
    return proc.returncode, stdout, stderr


async def _end_process(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    with contextlib.suppress(ProcessLookupError):
        proc.kill()
    with contextlib.suppress(OSError):
        await proc.wait()


def _relative_to_workspace(root: Path) -> Callable[[str], str | None]:
    """How one search names the paths ripgrep printed: each path's real place relative to `root`,
    None outside it. Every link is followed, but a folder is looked up once per search."""
    prefix = os.path.join(root, "")

    @cache
    def folder_inside(folder: str) -> str | None:
        real = os.path.join(os.path.realpath(folder), "")
        return real[len(prefix) :].replace(os.sep, "/") if real.startswith(prefix) else None

    @cache
    def relative(printed: str) -> str | None:
        path = os.path.join(root, printed)
        folder, name = os.path.split(path)
        if name not in ("", ".", "..") and not os.path.islink(path):
            inside = folder_inside(folder)
            if inside is not None:
                return inside + name
        resolved = Path(path).resolve(strict=False)
        return resolved.relative_to(root).as_posix() if resolved.is_relative_to(root) else None

    return relative


def _printed_lines(stdout: bytes) -> Iterator[str]:
    """What ripgrep printed, a line at a time: splitting it all at once holds Python's lock, and so
    every chat, for as long as that takes."""
    for chunk in io.BytesIO(stdout):
        yield from filter(None, chunk.decode("utf-8", errors="replace").splitlines())


def rg_matches(stdout: bytes, root: Path) -> Iterator[tuple[str, int, str]]:
    """The path, line number and line of each match inside `root` that `rg --json` printed."""
    relative = _relative_to_workspace(root)
    for raw_line in _printed_lines(stdout):
        try:
            event = cast(JsonObject, json.loads(raw_line))
        except json.JSONDecodeError:
            continue
        if event.get("type") != "match":
            continue
        data = cast(JsonObject, event.get("data") or {})
        printed = str(cast(JsonObject, data.get("path") or {}).get("text") or "")
        rel = relative(printed) if printed else None
        if rel is None:
            continue
        line = str(cast(JsonObject, data.get("lines") or {}).get("text") or "").rstrip("\r\n")
        yield rel, int(data.get("line_number") or 0), line


async def _grep_with_rg(
    rg_bin: str,
    root: Path,
    target: Path,
    pattern: str,
    opts: GrepOptions,
) -> list[JsonObject]:
    cmd = [
        rg_bin,
        "--json",
        "--no-heading",
        "--line-number",
        "--color=never",
        "--glob",
        "!.atlas-code/**",
    ]
    if opts.fixed_strings:
        cmd.append("-F")
    if not opts.case_sensitive:
        cmd.append("-i")
    if opts.glob:
        cmd.extend(["--glob", opts.glob])
    cmd.extend(["--", pattern, str(target)])

    returncode, stdout, stderr = await run_rg(cmd, root)
    # ripgrep exits 1 when no matches found, 2 on error (e.g. bad regex).
    if returncode not in (0, 1):
        raise ValueError(stderr.decode("utf-8", errors="replace").strip() or "ripgrep failed")
    return await asyncio.to_thread(_hashed_matches, stdout, root)


def _hashed_matches(stdout: bytes, root: Path) -> list[JsonObject]:
    return [
        {"path": rel, "line": number, "hash": line_hash(line), "text": line}
        for rel, number, line in rg_matches(stdout, root)
    ]


def _read_utf8_text(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if b"\x00" in raw[:8192]:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _grep_python(
    root: Path,
    target: Path,
    pattern: str,
    opts: GrepOptions,
) -> list[JsonObject]:
    flags = 0 if opts.case_sensitive else re.IGNORECASE
    regex_source = re.escape(pattern) if opts.fixed_strings else pattern
    try:
        compiled = re.compile(regex_source, flags)
    except re.error as err:
        raise ValueError(f"Invalid regex pattern: {err}") from err

    files = [target] if target.is_file() else _iter_workspace_files(root, target)
    matches: list[JsonObject] = []
    for file_path in files:
        resolved = file_path.resolve(strict=False)
        if not resolved.is_relative_to(root):
            continue
        rel = resolved.relative_to(root).as_posix()
        if opts.glob and not _glob_matches(rel, opts.glob):
            continue
        text_content = _read_utf8_text(resolved)
        if text_content is None:
            continue
        for idx, line in enumerate(_split_lines(text_content), start=1):
            if compiled.search(line):
                matches.append({"path": rel, "line": idx, "hash": line_hash(line), "text": line})
    return matches


async def grep_matches_raw(
    root: Path,
    target: Path,
    pattern: str,
    opts: GrepOptions,
) -> list[JsonObject]:
    """Return untruncated workspace grep matches via ripgrep or the Python fallback."""
    rg_bin = shutil.which("rg")
    if rg_bin is not None:
        return await _grep_with_rg(rg_bin, root, target, pattern, opts)
    return await asyncio.to_thread(_grep_python, root, target, pattern, opts)


def _iter_workspace_files(root: Path, base: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in _WALK_SKIP_DIRS)
        current = Path(dirpath)
        for filename in sorted(filenames):
            resolved = (current / filename).resolve(strict=False)
            if resolved.is_relative_to(root) and resolved.is_file():
                found.append(resolved)
    return found


async def glob_files(
    workspace: str | Path,
    *,
    pattern: str | None = None,
    path: str | None = None,
    limit: int = 200,
) -> JsonObject:
    """List workspace files matching optional `pattern` via `rg --files` or `os.walk`,
    newest modified first."""
    root = resolve_workspace_root(workspace)
    target, _ = resolve_workspace_path(root, path or ".", must_exist=True)
    capped = max(1, min(limit, 1000))

    rg_bin = shutil.which("rg")
    if rg_bin is not None:
        rel_files = await _glob_with_rg(rg_bin, root, target, pattern=pattern)
    else:
        rel_files = await asyncio.to_thread(_glob_python, root, target, pattern=pattern)

    sorted_files = await asyncio.to_thread(_newest_first, root, rel_files)
    total = len(sorted_files)
    return {
        "files": sorted_files[:capped],
        "total_files": total,
        "truncated": total > capped,
    }


def _newest_first(root: Path, rel_files: list[str]) -> list[str]:
    def _mtime_key(rel: str) -> tuple[float, str]:
        try:
            mtime = os.stat(os.path.join(root, rel)).st_mtime
        except OSError:
            mtime = 0.0
        return (-mtime, rel)

    return sorted(set(rel_files), key=_mtime_key)


async def _glob_with_rg(
    rg_bin: str,
    root: Path,
    target: Path,
    *,
    pattern: str | None,
) -> list[str]:
    cmd = [rg_bin, "--files", "--glob", "!.atlas-code/**"]
    if pattern:
        cmd.extend(["--glob", pattern])
    cmd.append(str(target))

    _, stdout, _ = await run_rg(cmd, root)
    return await asyncio.to_thread(_listed_files, stdout, root)


def _listed_files(stdout: bytes, root: Path) -> list[str]:
    relative = _relative_to_workspace(root)
    return [rel for path in _printed_lines(stdout) if (rel := relative(path)) is not None]


def _glob_python(root: Path, target: Path, *, pattern: str | None) -> list[str]:
    candidates = [target] if target.is_file() else _iter_workspace_files(root, target)
    results: list[str] = []
    for candidate in candidates:
        rel = candidate.relative_to(root).as_posix()
        if pattern and not _glob_matches(rel, pattern):
            continue
        results.append(rel)
    return results


async def _run_git(root: Path, *git_args: str) -> str | None:
    try:
        proc = await asyncio.create_subprocess_exec(
            "git",
            *git_args,
            cwd=str(root),
            env=paths.program_environment(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError:
        return None
    try:
        stdout_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=GIT_TIMEOUT_S)
    except TimeoutError:
        return None
    finally:
        await _end_process(proc)
    if proc.returncode != 0:
        return None
    return stdout_bytes.decode("utf-8", errors="replace").strip()


async def git_context(workspace: str | Path) -> JsonObject:
    """Inspect workspace git metadata and repo instruction files (`AGENTS.md`, `CLAUDE.md`)."""
    root = resolve_workspace_root(workspace)
    branch = await _run_git(root, "rev-parse", "--abbrev-ref", "HEAD")
    head = await _run_git(root, "rev-parse", "--short", "HEAD")
    status_summary = (await _run_git(root, "status", "--short")) or ""

    instruction_files: dict[str, str] = {}
    for candidate in _INSTRUCTION_CANDIDATES:
        try:
            resolved, rel = resolve_workspace_path(root, candidate, must_exist=True)
        except (WorkspaceBoundaryError, FileNotFoundError):
            continue
        if not resolved.is_file():
            continue
        try:
            raw = resolved.read_bytes()[:_MAX_INSTRUCTION_BYTES]
            instruction_files[rel] = raw.decode("utf-8", errors="replace")
        except OSError:
            continue

    return {
        "root": str(root),
        "branch": branch,
        "head": head,
        "dirty": bool(status_summary),
        "status_summary": status_summary,
        "instruction_files": instruction_files,
    }
