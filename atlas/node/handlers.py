"""Method dispatch for headless `atlas node` workers over WS /device.

Dispatches all 21 `code.*` device methods plus `coding.projects` and `coding.check` against the
local machine using Atlas's workspace-bounded executors and validates every request and response
against `DEVICE_METHODS`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import tempfile
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit, urlunsplit

from pydantic import BaseModel, ValidationError

from atlas import config_coding_agents, paths, process_families
from atlas.api import code_git_ops
from atlas.api.contracts.code_remote_ops import (
    CodeArchiveSegmentParams,
    CodeArchiveSegmentResult,
    CodeCheckpointRestoreParams,
    CodeCheckpointRestoreResult,
    CodeCheckpointSnapshotParams,
    CodeCheckpointSnapshotResult,
    CodeDiffSnapshotParams,
    CodeDiffSnapshotResult,
    CodeExternalPollParams,
    CodeExternalPollResult,
    CodeExternalStartParams,
    CodeExternalStartResult,
    CodeExternalStdinParams,
    CodeExternalStdinResult,
    CodeExternalStopParams,
    CodeExternalStopResult,
    CodeWorktreeCreateParams,
    CodeWorktreeCreateResult,
    CodeWorktreeFinalizeParams,
    CodeWorktreeFinalizeResult,
)
from atlas.api.contracts.code_tools import (
    CodeEditParams,
    CodeGitActionParams,
    CodeGitContextParams,
    CodeGitDiffParams,
    CodeGitStatusParams,
    CodeGitWorktreesParams,
    CodeGlobParams,
    CodeGrepParams,
    CodeReadParams,
    CodeScriptParams,
    CodeShellCheckParams,
    CodeShellParams,
    CodeShellStopParams,
    CodeSkillsCategory,
    CodeSkillsItem,
    CodeSkillsParams,
    CodeSkillsResult,
    CodeWriteParams,
)
from atlas.api.contracts.device import DeviceRefusalCode
from atlas.api.contracts.mac_coding_jobs import CodingCheckParams, CodingCheckResult
from atlas.api.contracts.project_folders import (
    LONGEST_ADDRESS,
    LONGEST_BRANCH,
    LONGEST_NAME,
    LONGEST_PATH,
    LONGEST_REPO,
    MOST_PROJECT_FOLDERS,
    CodingProjectsParams,
    CodingProjectsResult,
    GitHubOrigin,
    NoOrigin,
    OtherOrigin,
    ProjectFolder,
    ProjectOrigin,
)
from atlas.api.contracts.registry import DEVICE_METHODS
from atlas.code_hashline import HashlineEdit
from atlas.coding_agent_kinds import validate_harness_args, validate_harness_command
from atlas.config_coding_agents import CodeHarnessDescriptor
from atlas.harness.code_external_drivers import TurnLaunchConfig, build_driver
from atlas.harness.code_external_harness import build_child_environment
from atlas.tools import (
    code_checkpoints,
    code_local_exec,
    code_local_shell,
    code_script_exec,
    code_skills,
    code_worktree_tasks,
)
from atlas.tools.code_local_exec import (
    EditRequest,
    GrepOptions,
    WorkspaceBoundaryError,
    resolve_workspace_root,
)
from atlas.tools.code_local_shell import ShellCheckOptions, ShellRunOptions

type JsonObject = dict[str, Any]
type _MethodHandler = Callable[[BaseModel], Awaitable[JsonObject]]

_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_ORIGIN_URL_RE = re.compile(r'\[remote "origin"\][^\[]*?\burl\s*=\s*(\S+)', re.DOTALL)
_PROJECT_SKIP_DIRS = frozenset(
    {
        "node_modules",
        "Library",
        "Applications",
        "venv",
        "__pycache__",
        "target",
        "dist",
        "build",
    }
)
_MAX_PROJECT_DEPTH = 3
_MAX_DIR_ENTRIES = 400
_EXTERNAL_STDOUT_LIMIT = 4 * 1024 * 1024
_EXTERNAL_CANCEL_GRACE_S = 0.5
_EXTERNAL_SHUTDOWN_GRACE_S = 2.0
_MAX_FINISHED_EXTERNAL_JOBS = 32


@dataclass
class _RemoteExternalJob:
    job_id: str
    proc: asyncio.subprocess.Process
    family: process_families.Family
    cond: asyncio.Condition = field(default_factory=asyncio.Condition)
    lines: list[str] = field(default_factory=list[str])
    running: bool = True
    exit_code: int | None = None
    reader: asyncio.Task[None] | None = None


async def _write_lines_to_stdin(
    stdin: asyncio.StreamWriter | None, lines: Sequence[str], *, close_stdin: bool = False
) -> int:
    written = 0
    if stdin is not None and not stdin.is_closing():
        for line in lines:
            encoded = (line.rstrip("\r\n") + "\n").encode("utf-8")
            with contextlib.suppress(BrokenPipeError, ConnectionResetError, OSError):
                stdin.write(encoded)
                await stdin.drain()
                written += 1
        if close_stdin:
            with contextlib.suppress(OSError):
                stdin.close()
    return written


async def _stop_external_job(
    job: _RemoteExternalJob, cancel_lines: Sequence[str] = ()
) -> int | None:
    if cancel_lines and job.proc.returncode is None:
        await _write_lines_to_stdin(job.proc.stdin, cancel_lines, close_stdin=True)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(job.proc.wait(), timeout=_EXTERNAL_CANCEL_GRACE_S)
    elif job.proc.stdin is not None and not job.proc.stdin.is_closing():
        with contextlib.suppress(OSError):
            job.proc.stdin.close()
    if job.proc.returncode is None:
        job.family.terminate()
        try:
            await asyncio.wait_for(job.proc.wait(), timeout=_EXTERNAL_SHUTDOWN_GRACE_S)
        except TimeoutError:
            job.family.stop()
            with contextlib.suppress(OSError):
                await job.proc.wait()
        else:
            job.family.stop()
    else:
        job.family.stop()
    if job.reader is not None and not job.reader.done():
        job.reader.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await job.reader
    async with job.cond:
        job.running = False
        job.exit_code = job.proc.returncode
        job.cond.notify_all()
    return job.exit_code


class NodeRefusal(Exception):
    """A structured refusal returned to the engine as a `DeviceRefusal` frame."""

    def __init__(self, code: DeviceRefusalCode, message: str) -> None:
        super().__init__(message)
        self.code: DeviceRefusalCode = code
        self.message = message


def _map_exception(error: Exception) -> NodeRefusal:
    if isinstance(error, NodeRefusal):
        return error
    if isinstance(error, WorkspaceBoundaryError | PermissionError):
        return NodeRefusal("off_limits", str(error))
    if isinstance(error, FileNotFoundError | KeyError):
        msg = error.args[0] if isinstance(error, KeyError) and error.args else str(error)
        return NodeRefusal("not_found", str(msg))
    if isinstance(error, IsADirectoryError | NotADirectoryError | ValueError):
        return NodeRefusal("bad_request", str(error))
    return NodeRefusal("failed", str(error) or type(error).__name__)


def _atomic_write_utf8(target: Path, content: str) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix=".atlas-seg-", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(tmp_path, target)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def _archive_segment_sync(workspace: str, lines: list[str]) -> str | None:
    if not lines:
        return None
    root = resolve_workspace_root(workspace)
    dot_dir = root / ".atlas-code"
    if dot_dir.exists() and not dot_dir.resolve().is_relative_to(root):
        raise WorkspaceBoundaryError(".atlas-code escapes workspace root.")
    transcripts_dir = dot_dir / "transcripts"
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    resolved_dir = transcripts_dir.resolve()
    if not resolved_dir.is_relative_to(root):
        raise WorkspaceBoundaryError("Transcripts directory escapes workspace root.")

    highest = 0
    for entry in resolved_dir.iterdir():
        name = entry.name
        if name.startswith("segment-") and name.endswith(".jsonl"):
            stem = name.removeprefix("segment-").removesuffix(".jsonl")
            if stem.isdigit():
                highest = max(highest, int(stem))

    candidate = resolved_dir / f"segment-{highest + 1:03d}.jsonl"
    if not candidate.resolve(strict=False).is_relative_to(root):
        raise WorkspaceBoundaryError("Segment path escapes workspace root.")
    payload = "\n".join(lines) + "\n"
    _atomic_write_utf8(candidate, payload)
    return candidate.relative_to(root).as_posix()


def _git_dir(folder: Path) -> Path | None:
    dot = folder / ".git"
    try:
        if dot.is_dir():
            return dot
        if not dot.is_file():
            return None
        pointer = dot.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if pointer.startswith("gitdir:"):
        target = Path(pointer.removeprefix("gitdir:").strip())
        return target if target.is_absolute() else (folder / target).resolve()
    return None


def _read_text_quiet(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _origin_url(folder: Path) -> str:
    git_dir = _git_dir(folder)
    if git_dir is None:
        return ""
    commondir = _read_text_quiet(git_dir / "commondir").strip()
    base = (git_dir / commondir).resolve() if commondir else git_dir
    match = _ORIGIN_URL_RE.search(_read_text_quiet(base / "config"))
    return match.group(1).strip() if match else ""


def _strip_url_credentials(raw: str) -> str:
    parts = urlsplit(raw)
    if not parts.scheme or not parts.netloc:
        return raw
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    netloc = f"{host}:{parts.port}" if parts.port is not None else host
    return urlunsplit((parts.scheme, netloc, parts.path, parts.query, ""))


def _github_repo_from_url(raw: str) -> str | None:
    cleaned = raw.removesuffix("/").removesuffix(".git")
    scp_prefixes = ("git@github.com:", "ssh://git@github.com/", "https://github.com/")
    for prefix in scp_prefixes:
        if cleaned.startswith(prefix):
            slug = cleaned.removeprefix(prefix).lstrip("/")
            if _GITHUB_REPO_RE.fullmatch(slug) and len(slug) <= LONGEST_REPO:
                return slug
    parts = urlsplit(cleaned)
    if (parts.hostname or "").lower() == "github.com":
        slug = parts.path.lstrip("/")
        if _GITHUB_REPO_RE.fullmatch(slug) and len(slug) <= LONGEST_REPO:
            return slug
    return None


def _project_origin(folder: Path, home: Path) -> ProjectOrigin:
    raw = _origin_url(folder)
    if not raw:
        return NoOrigin(kind="none")
    if (repo := _github_repo_from_url(raw)) is not None:
        return GitHubOrigin(kind="github", repo=repo)
    address = _strip_url_credentials(raw)
    if "://" not in address and not address.startswith("git@"):
        candidate = Path(address).expanduser()
        if candidate.is_absolute():
            with contextlib.suppress(OSError, ValueError):
                rel = candidate.resolve(strict=False).relative_to(home).as_posix()
                address = f"~/{rel}" if rel != "." else "~/"
    address = address[:LONGEST_ADDRESS]
    return OtherOrigin(kind="other", address=address) if address else NoOrigin(kind="none")


def _child_dirs(folder: Path) -> list[Path]:
    try:
        with os.scandir(folder) as entries:
            found: list[Path] = []
            for entry in entries:
                if len(found) >= _MAX_DIR_ENTRIES:
                    break
                if entry.name.startswith(".") or entry.name in _PROJECT_SKIP_DIRS:
                    continue
                if entry.is_dir(follow_symlinks=False):
                    found.append(Path(entry.path))
            return sorted(found)
    except OSError:
        return []


def _walk_repos(start: Path, home: Path) -> tuple[list[ProjectFolder], bool]:
    queue: list[tuple[Path, int]] = [(start, 0)]
    seen: set[Path] = set()
    folders: list[ProjectFolder] = []
    cut = False

    while queue:
        current, depth = queue.pop(0)
        try:
            resolved = current.resolve(strict=True)
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)

        if _git_dir(resolved) is not None:
            entry = _to_project_folder(resolved, home)
            if entry is not None:
                if len(folders) >= MOST_PROJECT_FOLDERS:
                    cut = True
                    break
                folders.append(entry)
            continue

        if depth < _MAX_PROJECT_DEPTH:
            queue.extend((child, depth + 1) for child in _child_dirs(resolved))

    return folders, cut


def _to_project_folder(repo: Path, home: Path) -> ProjectFolder | None:
    if repo == home or not repo.is_relative_to(home):
        return None
    rel = repo.relative_to(home).as_posix()
    tilde_path = f"~/{rel}"
    name = repo.name[:LONGEST_NAME]
    if not name or len(tilde_path) > LONGEST_PATH:
        return None
    raw_branch = code_git_ops.head_branch(repo).strip()
    branch = raw_branch[:LONGEST_BRANCH] if raw_branch else None
    return ProjectFolder(
        name=name,
        path=tilde_path,
        branch=branch,
        origin=_project_origin(repo, home),
    )


def _discover_projects(root: Path | None) -> JsonObject:
    home = Path.home().resolve()
    scan_root = paths.expand_user_path(root).resolve() if root is not None else home
    if not scan_root.is_dir():
        return CodingProjectsResult(folders=[], cut=False, not_allowed=[]).model_dump(mode="json")
    folders, cut = _walk_repos(scan_root, home)
    return CodingProjectsResult(folders=folders, cut=cut, not_allowed=[]).model_dump(mode="json")


class NodeDispatcher:
    """Dispatches WS /device asks to local Atlas Code executors."""

    def __init__(self, *, root: Path | None = None) -> None:
        self._root = root
        self._external_jobs: dict[str, _RemoteExternalJob] = {}
        self._handlers: dict[str, _MethodHandler] = {
            "code.read": self._code_read,
            "code.edit": self._code_edit,
            "code.write": self._code_write,
            "code.grep": self._code_grep,
            "code.glob": self._code_glob,
            "code.shell": self._code_shell,
            "code.shell_check": self._code_shell_check,
            "code.shell_stop": self._code_shell_stop,
            "code.script": self._code_script,
            "code.skills": self._code_skills,
            "code.git_context": self._code_git_context,
            "code.git_status": self._code_git_status,
            "code.git_diff": self._code_git_diff,
            "code.git_worktrees": self._code_git_worktrees,
            "code.git_action": self._code_git_action,
            "code.checkpoint_snapshot": self._code_checkpoint_snapshot,
            "code.checkpoint_restore": self._code_checkpoint_restore,
            "code.diff_snapshot": self._code_diff_snapshot,
            "code.archive_segment": self._code_archive_segment,
            "code.worktree_create": self._code_worktree_create,
            "code.worktree_finalize": self._code_worktree_finalize,
            "code.external_start": self._code_external_start,
            "code.external_poll": self._code_external_poll,
            "code.external_stdin": self._code_external_stdin,
            "code.external_stop": self._code_external_stop,
            "coding.projects": self._coding_projects,
            "coding.check": self._coding_check,
        }

    async def close_all(self) -> None:
        """Stop every running remote external harness job owned by this dispatcher."""
        jobs = list(self._external_jobs.values())
        self._external_jobs.clear()
        for job in jobs:
            with contextlib.suppress(Exception):
                await _stop_external_job(job)

    @property
    def supported_methods(self) -> frozenset[str]:
        return frozenset(self._handlers)

    async def dispatch(self, method: str, raw_params: JsonObject) -> JsonObject:
        """Validate `raw_params`, run the matching handler, and return a validated result dict."""
        handler = self._handlers.get(method)
        contract = DEVICE_METHODS.get(method)
        if handler is None or contract is None:
            raise NodeRefusal("bad_request", f"Unsupported method {method!r} on atlas node.")
        try:
            params = contract.params.model_validate(raw_params)
        except ValidationError as error:
            raise NodeRefusal("bad_request", str(error)) from error
        try:
            raw_result = await handler(params)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            raise _map_exception(error) from error
        validated = contract.result.model_validate(raw_result)
        return cast(JsonObject, validated.model_dump(mode="json"))

    async def _code_read(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeReadParams, raw)
        return await asyncio.to_thread(
            code_local_exec.read_file,
            params.workspace,
            params.path,
            start_line=params.start_line,
            limit=params.limit,
        )

    async def _code_edit(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeEditParams, raw)
        edits = [
            HashlineEdit(
                op=item.op,
                start_ref=item.start_ref,
                end_ref=item.end_ref,
                content=item.content,
            )
            for item in params.edits
        ]
        request = EditRequest(
            edits=edits,
            old_string=params.old_string,
            new_string=params.new_string,
            replace_all=params.replace_all,
        )
        return await asyncio.to_thread(
            code_local_exec.edit_file, params.workspace, params.path, request
        )

    async def _code_write(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeWriteParams, raw)
        return await asyncio.to_thread(
            code_local_exec.write_file, params.workspace, params.path, content=params.content
        )

    async def _code_grep(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeGrepParams, raw)
        opts = GrepOptions(
            path=params.path,
            glob=params.glob,
            fixed_strings=params.fixed_strings,
            case_sensitive=params.case_sensitive,
            max_matches=params.max_matches,
        )
        return await code_local_exec.grep_files(params.workspace, params.pattern, opts)

    async def _code_glob(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeGlobParams, raw)
        return await code_local_exec.glob_files(
            params.workspace, pattern=params.pattern, path=params.path, limit=params.limit
        )

    async def _code_shell(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeShellParams, raw)
        opts = ShellRunOptions(
            seconds=params.seconds,
            background=params.background,
            unsandboxed=params.unsandboxed,
            cwd=params.cwd,
        )
        return await code_local_shell.run_shell(params.workspace, params.command, opts)

    async def _code_shell_check(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeShellCheckParams, raw)
        opts = ShellCheckOptions(seconds=params.seconds, pattern=params.pattern)
        return await code_local_shell.check_shell(params.job_id, opts)

    async def _code_shell_stop(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeShellStopParams, raw)
        return await code_local_shell.stop_shell(params.job_id)

    async def _code_script(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeScriptParams, raw)
        return await code_script_exec.run_script(
            params.workspace,
            params.code,
            allow_mutations=params.allow_mutations,
            seconds=params.seconds,
        )

    async def _code_skills(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeSkillsParams, raw)
        if params.action == "read":
            if not params.name:
                raise NodeRefusal("bad_request", "name is required when action is 'read'.")
            loaded = await asyncio.to_thread(
                code_skills.read_code_skill, params.workspace, params.name, file=params.file
            )
            return CodeSkillsResult(
                name=str(loaded["name"]),
                path=str(loaded["path"]),
                content=str(loaded["content"]),
                sibling_files=list(loaded["sibling_files"]),
                truncated=bool(loaded["truncated"]),
            ).model_dump(mode="json")

        await asyncio.to_thread(resolve_workspace_root, params.workspace)
        found = await asyncio.to_thread(code_skills.discover_code_skills, params.workspace)
        tree = code_skills.build_skill_tree(found)
        categories = [
            CodeSkillsCategory(name=cat.name, count=cat.count, summary=cat.summary) for cat in tree
        ]
        items: list[CodeSkillsItem] = []
        if params.category is not None:
            cat_key = params.category.strip().strip("/").lower()
            matched = next((cat for cat in tree if cat.name == cat_key), None)
            if matched is not None:
                items = [
                    CodeSkillsItem(
                        name=s.name,
                        category=s.category,
                        description=s.description,
                        path=s.rel_path,
                    )
                    for s in matched.skills
                ]
        return CodeSkillsResult(
            categories=categories, skills=items, total_skills=len(found)
        ).model_dump(mode="json")

    async def _code_git_context(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeGitContextParams, raw)
        return await code_local_exec.git_context(params.workspace)

    async def _code_git_status(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeGitStatusParams, raw)
        result = await asyncio.to_thread(code_git_ops.git_status, params.workspace)
        return result.model_dump(mode="json")

    async def _code_git_diff(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeGitDiffParams, raw)
        result = await asyncio.to_thread(
            code_git_ops.git_diff, params.workspace, path=params.path, staged=params.staged
        )
        return result.model_dump(mode="json")

    async def _code_git_worktrees(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeGitWorktreesParams, raw)
        result = await asyncio.to_thread(code_git_ops.git_worktrees, params.workspace)
        return result.model_dump(mode="json")

    async def _code_git_action(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeGitActionParams, raw)
        options = code_git_ops.GitActionOptions(
            paths=params.paths,
            message=params.message,
            branch=params.branch,
            worktree_path=params.worktree_path,
            base_branch=params.base_branch,
            title=params.title,
            body=params.body,
            draft=params.draft,
            patch=params.patch,
        )
        result = await asyncio.to_thread(
            code_git_ops.git_action, params.workspace, params.action, options
        )
        return result.model_dump(mode="json")

    async def _code_checkpoint_snapshot(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeCheckpointSnapshotParams, raw)
        tree_sha = await asyncio.to_thread(code_checkpoints.snapshot_workspace, params.workspace)
        return CodeCheckpointSnapshotResult(tree_sha=tree_sha).model_dump(mode="json")

    async def _code_checkpoint_restore(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeCheckpointRestoreParams, raw)
        summary = await asyncio.to_thread(
            code_checkpoints.restore_workspace, params.workspace, params.tree_sha
        )
        return CodeCheckpointRestoreResult(summary=summary).model_dump(mode="json")

    async def _code_diff_snapshot(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeDiffSnapshotParams, raw)
        snap = await asyncio.to_thread(
            code_checkpoints.workspace_diff_snapshot,
            params.workspace,
            max_diff_chars=params.max_diff_chars,
        )
        if snap is None:
            return CodeDiffSnapshotResult().model_dump(mode="json")
        return CodeDiffSnapshotResult(
            branch=snap.branch,
            status_short=snap.status_short,
            diff=snap.diff,
            truncated=snap.truncated,
        ).model_dump(mode="json")

    async def _code_archive_segment(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeArchiveSegmentParams, raw)
        rel_path = await asyncio.to_thread(_archive_segment_sync, params.workspace, params.lines)
        return CodeArchiveSegmentResult(path=rel_path).model_dump(mode="json")

    async def _code_worktree_create(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeWorktreeCreateParams, raw)
        created = await asyncio.to_thread(
            code_worktree_tasks.create_task_worktree,
            params.workspace,
            params.description,
            params.token,
        )
        return CodeWorktreeCreateResult(
            parent_workspace=created.parent_workspace,
            worktree_path=created.worktree_path,
            branch=created.branch,
            base_head=created.base_head,
        ).model_dump(mode="json")

    async def _code_worktree_finalize(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeWorktreeFinalizeParams, raw)
        outcome = await asyncio.to_thread(
            code_worktree_tasks.finalize_task_worktree,
            params.parent_workspace,
            params.worktree_path,
            params.branch,
            params.base_head,
        )
        return CodeWorktreeFinalizeResult(
            worktree_path=outcome.worktree_path,
            branch=outcome.branch,
            changed=outcome.changed,
            cleaned=outcome.cleaned,
            summary=outcome.summary,
        ).model_dump(mode="json")

    async def _coding_projects(self, raw: BaseModel) -> JsonObject:
        _ = cast(CodingProjectsParams, raw)
        return await asyncio.to_thread(_discover_projects, self._root)

    async def _coding_check(self, raw: BaseModel) -> JsonObject:
        params = cast(CodingCheckParams, raw)

        def _check() -> dict[str, bool]:
            return {
                cmd: config_coding_agents.find_code_harness_binary(cmd) is not None
                for cmd in params.commands
            }

        installed = await asyncio.to_thread(_check)
        return CodingCheckResult(installed=installed).model_dump(mode="json")

    def _prune_finished_external_jobs(self) -> None:
        finished = [jid for jid, job in self._external_jobs.items() if not job.running]
        while len(finished) > _MAX_FINISHED_EXTERNAL_JOBS:
            self._external_jobs.pop(finished.pop(0), None)

    async def _drain_external_stdout(self, job: _RemoteExternalJob) -> None:
        assert job.proc.stdout is not None
        try:
            while True:
                raw = await job.proc.stdout.readline()
                if not raw:
                    break
                text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                async with job.cond:
                    job.lines.append(text)
                    job.cond.notify_all()
            with contextlib.suppress(OSError):
                await job.proc.wait()
        finally:
            job.family.stop()
            async with job.cond:
                job.running = False
                job.exit_code = job.proc.returncode
                job.cond.notify_all()

    async def _code_external_start(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeExternalStartParams, raw)
        if (cmd_err := validate_harness_command(params.command)) is not None:
            raise NodeRefusal("bad_request", cmd_err)
        if (args_err := validate_harness_args(params.args)) is not None:
            raise NodeRefusal("bad_request", args_err)
        workspace = await asyncio.to_thread(resolve_workspace_root, params.workspace)
        binary = await asyncio.to_thread(
            config_coding_agents.find_code_harness_binary, params.command
        )
        if binary is None:
            raise NodeRefusal(
                "not_found",
                f"{params.harness_name} isn't installed on this computer. "
                f"Install `{params.command}` or switch back to Atlas Code.",
            )
        descriptor = CodeHarnessDescriptor(
            id=params.harness_id,
            name=params.harness_name,
            kind=params.kind,
            command=params.command,
            args=tuple(params.args),
            default_model=params.default_model,
        )
        cfg = TurnLaunchConfig(
            descriptor=descriptor,
            binary=str(binary),
            prompt=params.prompt,
            workspace_root=str(workspace),
            approval_mode=params.approval_mode,
            model_override=params.model_override,
            external_session_id=params.external_session_id,
        )
        spec, _ = build_driver(cfg)
        options = process_families.SpawnOptions(
            stdin=asyncio.subprocess.PIPE
            if spec.keep_stdin_open or spec.told is not None
            else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            limit=_EXTERNAL_STDOUT_LIMIT,
        )
        proc, family = await process_families.start_async(
            spec.argv,
            cwd=workspace,
            env=build_child_environment(spec.extra_env),
            options=options,
        )
        initial_lines = [
            json.dumps(item, separators=(",", ":"), ensure_ascii=False)
            for item in spec.initial_stdin
        ]
        if initial_lines:
            await _write_lines_to_stdin(proc.stdin, initial_lines, close_stdin=False)
        if spec.told is not None and proc.stdin is not None:
            with contextlib.suppress(BrokenPipeError, ConnectionResetError, OSError):
                proc.stdin.write(spec.told.encode("utf-8"))
                await proc.stdin.drain()
            with contextlib.suppress(OSError):
                proc.stdin.close()
        self._prune_finished_external_jobs()
        job_id = f"ext-{uuid.uuid4().hex[:12]}"
        job = _RemoteExternalJob(job_id=job_id, proc=proc, family=family)
        job.reader = asyncio.create_task(self._drain_external_stdout(job))
        self._external_jobs[job_id] = job
        return CodeExternalStartResult(job_id=job_id, running=job.running).model_dump(mode="json")

    async def _code_external_poll(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeExternalPollParams, raw)
        job = self._external_jobs.get(params.job_id)
        if job is None:
            raise NodeRefusal("not_found", f"External harness job {params.job_id!r} not found.")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + params.seconds
        async with job.cond:
            while len(job.lines) <= params.cursor and job.running:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    break
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(job.cond.wait(), timeout=remaining)
            chunk = job.lines[params.cursor :]
            next_cursor = params.cursor + len(chunk)
            running = job.running
            exit_code = job.exit_code
        return CodeExternalPollResult(
            job_id=params.job_id,
            lines=chunk,
            next_cursor=next_cursor,
            running=running,
            exit_code=exit_code,
        ).model_dump(mode="json")

    async def _code_external_stdin(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeExternalStdinParams, raw)
        job = self._external_jobs.get(params.job_id)
        if job is None:
            raise NodeRefusal("not_found", f"External harness job {params.job_id!r} not found.")
        written = await _write_lines_to_stdin(
            job.proc.stdin, params.lines, close_stdin=params.close_stdin
        )
        return CodeExternalStdinResult(
            job_id=params.job_id, written=written, running=job.running
        ).model_dump(mode="json")

    async def _code_external_stop(self, raw: BaseModel) -> JsonObject:
        params = cast(CodeExternalStopParams, raw)
        job = self._external_jobs.pop(params.job_id, None)
        if job is None:
            return CodeExternalStopResult(
                job_id=params.job_id, stopped=False, exit_code=None
            ).model_dump(mode="json")
        exit_code = await _stop_external_job(job, params.cancel_lines)
        return CodeExternalStopResult(
            job_id=params.job_id, stopped=True, exit_code=exit_code
        ).model_dump(mode="json")


__all__ = ["NodeDispatcher", "NodeRefusal"]
