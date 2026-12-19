"""Local git reads and explicit user-triggered git actions for Atlas Code workspaces.

Every call runs `git` as an argument list (never a shell) inside a validated workspace root, and
every path the user names must resolve strictly inside that workspace. Paths in results are
relative to the workspace (not the repository root) when the workspace is a repo subfolder.
Synchronous: async callers wrap these in `asyncio.to_thread`."""

import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from atlas import paths as atlas_paths
from atlas.api.contracts.code_sessions import CodeGitRepoEntry
from atlas.api.contracts.code_tools import (
    CodeGitActionKind,
    CodeGitActionResult,
    CodeGitDiffResult,
    CodeGitFileEntry,
    CodeGitFileStatus,
    CodeGitStatusResult,
    CodeGitWorktreeEntry,
    CodeGitWorktreesResult,
)
from atlas.tools.code_local_exec import (
    WorkspaceBoundaryError,
    resolve_workspace_path,
    resolve_workspace_root,
)

GIT_TIMEOUT_S = 20.0
GIT_NETWORK_TIMEOUT_S = 60.0
MAX_DIFF_CHARS = 200_000
MAX_STATUS_FILES = 2_000
_MAX_COUNTED_BYTES = 2 * 1024 * 1024
_SCAN_DIR_ENTRIES = 400
_SCAN_SKIP = frozenset({"node_modules", "Library", "Applications", "venv", "__pycache__"})
_GIT_PASSTHROUGH_ENV = (
    "HOME",
    "USER",
    "LOGNAME",
    "XDG_CONFIG_HOME",
    "SSH_AUTH_SOCK",
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    "GIT_SSH_COMMAND",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GH_HOST",
    "GH_CONFIG_DIR",
)
_PR_URL_RE = re.compile(r"https?://\S+/pull/\d+")
_ANY_URL_RE = re.compile(r"https?://\S+")
_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")
_COMMON_FOLDERS = (
    "code",
    "Code",
    "src",
    "dev",
    "Developer",
    "projects",
    "Projects",
    "repos",
    "git",
    "work",
    "workspace",
    "Documents/GitHub",
)
_AHEAD_RE = re.compile(r"ahead (\d+)")
_BEHIND_RE = re.compile(r"behind (\d+)")
_ORIGIN_URL_RE = re.compile(r'\[remote "origin"\][^\[]*?\burl\s*=\s*(\S+)', re.DOTALL)


class GitOpError(ValueError):
    """A refused or failed git operation; the message says why in the user's words."""


@dataclass(frozen=True)
class _Ran:
    ok: bool
    stdout: str
    stderr: str


def _git_env() -> dict[str, str]:
    env = atlas_paths.program_environment()
    for name in _GIT_PASSTHROUGH_ENV:
        if (value := os.environ.get(name)) is not None:
            env[name] = value
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"})
    return env


def _git(root: Path, *args: str, timeout: float = GIT_TIMEOUT_S) -> _Ran:
    try:
        done = subprocess.run(
            ["git", "-c", "core.quotePath=false", "-c", "color.ui=never", *args],
            cwd=root,
            env=_git_env(),
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as error:
        raise GitOpError("git isn't installed on this computer.") from error
    except subprocess.TimeoutExpired as error:
        raise GitOpError(f"git {args[0]} took longer than {timeout:.0f}s.") from error
    return _Ran(done.returncode == 0, done.stdout, done.stderr)


def _failure(ran: _Ran) -> str:
    words = (ran.stderr or ran.stdout).strip().splitlines()
    return words[-1] if words else "git failed."


def _repo_root(workspace: str) -> Path:
    try:
        root = resolve_workspace_root(workspace)
    except WorkspaceBoundaryError as error:
        raise GitOpError(str(error)) from error
    if not _git(root, "rev-parse", "--is-inside-work-tree").ok:
        raise GitOpError(f"{root} isn't inside a git repository.")
    return root


def _inside(root: Path, raw: str) -> str:
    try:
        _, rel = resolve_workspace_path(root, raw)
    except WorkspaceBoundaryError as error:
        raise GitOpError(str(error)) from error
    return rel or "."


def _head(root: Path) -> str | None:
    ran = _git(root, "rev-parse", "--verify", "--quiet", "HEAD")
    return (ran.stdout.strip() or None) if ran.ok else None


# --- status -------------------------------------------------------------------------------


def _parse_branch_header(header: str) -> tuple[str | None, int, int]:
    text = header.removeprefix("## ")
    for unborn in ("No commits yet on ", "Initial commit on "):
        if text.startswith(unborn):
            return text.removeprefix(unborn).strip() or None, 0, 0
    name, _, tracking = text.partition(" [")
    branch = name.split("...", 1)[0].strip()
    detached = branch.startswith("HEAD (no branch)") or not branch
    ahead = _AHEAD_RE.search(tracking)
    behind = _BEHIND_RE.search(tracking)
    return (
        None if detached else branch,
        int(ahead.group(1)) if ahead else 0,
        int(behind.group(1)) if behind else 0,
    )


_LETTERS: dict[str, CodeGitFileStatus] = {
    "M": "M",
    "A": "A",
    "D": "D",
    "R": "R",
    "C": "C",
    "U": "U",
    "T": "T",
}


def _status_letter(x: str, y: str) -> CodeGitFileStatus:
    """One letter for a porcelain `XY`: `??` untracked, `U` unmerged (either side `U`, or both
    added or both deleted), else the index's letter, or the worktree's when the index is clean."""
    if x == "?" and y == "?":
        return "??"
    if "U" in (x, y) or (x == y and x in "AD"):
        return "U"
    return _LETTERS.get(x if x != " " else y, "M")


def _status_entries(raw: str, prefix: str) -> list[CodeGitFileEntry]:
    parts = raw.split("\0")
    files: list[CodeGitFileEntry] = []
    index = 0
    while index < len(parts) and len(files) < MAX_STATUS_FILES:
        entry = parts[index]
        index += 1
        if len(entry) < 4 or entry.startswith("## "):
            continue
        x, y, path = entry[0], entry[1], entry[3:]
        if x in "RC":
            index += 1  # the rename's source path follows as its own field
        untracked = x == "?" and y == "?"
        files.append(
            CodeGitFileEntry(
                path=path.removeprefix(prefix),
                status=_status_letter(x, y),
                staged=not untracked and x != " ",
                unstaged=not untracked and y != " ",
                untracked=untracked,
            )
        )
    return files


def _numstat(root: Path, *, cached: bool) -> dict[str, tuple[int, int]]:
    args = ["diff", "--numstat", "--relative", "--no-renames", "--no-ext-diff", "-z"]
    ran = _git(root, *args, *(["--cached"] if cached else []))
    counts: dict[str, tuple[int, int]] = {}
    if not ran.ok:
        return counts
    for record in ran.stdout.split("\0"):
        added, _, rest = record.partition("\t")
        removed, _, path = rest.partition("\t")
        if path:
            counts[path] = (
                int(added) if added.isdigit() else 0,
                int(removed) if removed.isdigit() else 0,
            )
    return counts


def _counted_lines(path: Path) -> int:
    try:
        if not path.is_file() or path.stat().st_size > _MAX_COUNTED_BYTES:
            return 0
        data = path.read_bytes()
    except OSError:
        return 0
    if b"\0" in data[:8192]:
        return 0
    return data.count(b"\n") + (0 if not data or data.endswith(b"\n") else 1)


def _with_counts(root: Path, files: list[CodeGitFileEntry]) -> list[CodeGitFileEntry]:
    staged, unstaged = _numstat(root, cached=True), _numstat(root, cached=False)
    counted: list[CodeGitFileEntry] = []
    for entry in files:
        if entry.untracked:
            added, removed = _counted_lines(root / entry.path), 0
        else:
            first, second = staged.get(entry.path, (0, 0)), unstaged.get(entry.path, (0, 0))
            added, removed = first[0] + second[0], first[1] + second[1]
        counted.append(entry.model_copy(update={"added": added, "removed": removed}))
    return counted


def git_status(workspace: str) -> CodeGitStatusResult:
    """Branch, HEAD, ahead/behind and per-file staged/unstaged/untracked status with line counts.
    A file's `status` is git's letter for it (index first, else worktree), or `??` untracked."""
    root = _repo_root(workspace)
    prefix = _git(root, "rev-parse", "--show-prefix").stdout.strip()
    ran = _git(root, "status", "--porcelain=v1", "-b", "-z", "--untracked-files=all", "--", ".")
    if not ran.ok:
        raise GitOpError(_failure(ran))
    header = ran.stdout.split("\0", 1)[0]
    branch, ahead, behind = (
        _parse_branch_header(header) if header.startswith("## ") else (None, 0, 0)
    )
    files = _with_counts(root, _status_entries(ran.stdout, prefix))
    return CodeGitStatusResult(
        root=str(root),
        branch=branch,
        head=_head(root),
        ahead=ahead,
        behind=behind,
        dirty=bool(files),
        files=files,
    )


# --- diff ---------------------------------------------------------------------------------


def _line_counts(diff: str) -> tuple[int, int]:
    added = removed = 0
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed


def _untracked(root: Path, rel: str) -> bool:
    return not _git(root, "ls-files", "--error-unmatch", "--", rel).ok and (root / rel).is_file()


def git_diff(workspace: str, *, path: str | None = None, staged: bool = False) -> CodeGitDiffResult:
    """Unified diff of the workspace (or one file in it), unstaged or `staged`, bounded at
    `MAX_DIFF_CHARS` with `truncated`; an untracked file's diff shows it as all added."""
    root = _repo_root(workspace)
    rel = _inside(root, path) if path is not None else None
    base = ["diff", "--no-color", "--no-ext-diff"]
    if rel is not None and not staged and _untracked(root, rel):
        ran = _git(root, *base, "--no-index", "--", os.devnull, rel)
        text = ran.stdout  # --no-index exits 1 when the files differ
    else:
        ran = _git(root, *base, "--relative", *(["--cached"] if staged else []), "--", rel or ".")
        if not ran.ok:
            raise GitOpError(_failure(ran))
        text = ran.stdout
    added, removed = _line_counts(text)
    truncated = len(text) > MAX_DIFF_CHARS
    return CodeGitDiffResult(
        root=str(root),
        diff=text[:MAX_DIFF_CHARS] if truncated else text,
        added=added,
        removed=removed,
        truncated=truncated,
    )


# --- worktrees ----------------------------------------------------------------------------


def _worktree_entries(raw: str) -> list[CodeGitWorktreeEntry]:
    entries: list[CodeGitWorktreeEntry] = []
    for block in raw.strip().split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            fields[key] = value
        if "worktree" not in fields:
            continue
        branch = fields.get("branch")
        entries.append(
            CodeGitWorktreeEntry(
                path=fields["worktree"],
                branch=branch.removeprefix("refs/heads/") if branch else None,
                head=fields.get("HEAD") or None,
                is_main=not entries,
                is_bare="bare" in fields,
            )
        )
    return entries


def git_worktrees(workspace: str) -> CodeGitWorktreesResult:
    """The repository's worktrees (the main one first) and its local branch names."""
    root = _repo_root(workspace)
    listed = _git(root, "worktree", "list", "--porcelain")
    branches = _git(root, "branch", "--format=%(refname:short)")
    return CodeGitWorktreesResult(
        root=str(root),
        worktrees=_worktree_entries(listed.stdout) if listed.ok else [],
        branches=[line.strip() for line in branches.stdout.splitlines() if line.strip()],
    )


# --- actions ------------------------------------------------------------------------------


def _valid_branch(root: Path, branch: str | None) -> str:
    name = (branch or "").strip()
    if not name or name.startswith("-") or "@{" in name:
        raise GitOpError(f"{name or 'An empty name'!r} isn't a valid branch name.")
    if not _git(root, "check-ref-format", "--branch", name).ok:
        raise GitOpError(f"{name!r} isn't a valid branch name.")
    return name


def _current_branch(root: Path) -> str | None:
    ran = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    return (ran.stdout.strip() or None) if ran.ok else None


def _toplevel(root: Path) -> Path:
    top = _git(root, "rev-parse", "-".join(("--show", "toplevel")))
    return Path(top.stdout.strip()).resolve() if top.ok and top.stdout.strip() else root


def _worktree_destination(root: Path, branch: str, worktree_path: str | None) -> Path:
    repo_top = _toplevel(root)
    raw = (worktree_path or "").strip()
    if raw:
        if raw.startswith("-"):
            raise GitOpError(f"{raw!r} isn't a valid worktree path.")
        candidate = Path(raw).expanduser()
        dest = (
            candidate.resolve()
            if candidate.is_absolute()
            else (repo_top.parent / candidate).resolve()
        )
    else:
        safe = _SAFE_SEGMENT_RE.sub("-", branch).strip("-.") or "worktree"
        dest = (repo_top.parent / f"{repo_top.name}-{safe}").resolve()
    if dest == dest.parent or dest == repo_top or dest == repo_top.parent:
        raise GitOpError(f"Refusing worktree path {dest}: pick a dedicated folder.")
    if dest.exists():
        raise GitOpError(f"Worktree path already exists: {dest}.")
    return dest


def _worktree_create(
    root: Path, *, branch: str | None, worktree_path: str | None, base_branch: str | None
) -> CodeGitActionResult:
    name = _valid_branch(root, branch)
    base = _valid_branch(root, base_branch) if (base_branch or "").strip() else None
    dest = _worktree_destination(root, name, worktree_path)
    exists = _git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{name}").ok
    if exists:
        args = ["worktree", "add", str(dest), name]
    else:
        args = ["worktree", "add", "-b", name, str(dest), *([base] if base else [])]
    ran = _git(root, *args)
    if not ran.ok:
        return CodeGitActionResult(ok=False, action="worktree_create", summary=_failure(ran))
    resolved = str(dest.resolve())
    return CodeGitActionResult(
        ok=True,
        action="worktree_create",
        branch=name,
        worktree_path=resolved,
        summary=f"Created worktree for {name} at {resolved}.",
    )


def _worktree_remove(root: Path, *, worktree_path: str | None) -> CodeGitActionResult:
    raw = (worktree_path or "").strip()
    if not raw:
        raise GitOpError("Name the worktree_path to remove.")
    listed = _git(root, "worktree", "list", "--porcelain")
    if not listed.ok:
        return CodeGitActionResult(ok=False, action="worktree_remove", summary=_failure(listed))
    target_real = os.path.realpath(Path(raw).expanduser())
    matched = next(
        (
            entry
            for entry in _worktree_entries(listed.stdout)
            if os.path.realpath(entry.path) == target_real
        ),
        None,
    )
    if matched is None:
        raise GitOpError(f"{raw!r} isn't an attached worktree of this repository.")
    if matched.is_main:
        raise GitOpError("Refusing to remove the main worktree.")
    ran = _git(root, "worktree", "remove", matched.path)
    if not ran.ok:
        return CodeGitActionResult(ok=False, action="worktree_remove", summary=_failure(ran))
    return CodeGitActionResult(
        ok=True,
        action="worktree_remove",
        branch=matched.branch,
        worktree_path=matched.path,
        summary=f"Removed worktree {matched.path}.",
    )


def _push(root: Path, *, branch: str | None, paths: Sequence[str]) -> CodeGitActionResult:
    raw_branch = (branch or "").strip()
    if raw_branch.startswith("-") or any(p.strip().startswith("-") for p in paths):
        raise GitOpError("Force-push or flag arguments aren't allowed on push.")
    if raw_branch:
        target = _valid_branch(root, raw_branch)
    else:
        current = _current_branch(root)
        if current is None:
            raise GitOpError("Cannot push from a detached HEAD: check out a branch first.")
        target = current
    ran = _git(root, "push", "-u", "origin", target, timeout=GIT_NETWORK_TIMEOUT_S)
    if not ran.ok:
        return CodeGitActionResult(ok=False, action="push", branch=target, summary=_failure(ran))
    return CodeGitActionResult(
        ok=True,
        action="push",
        branch=target,
        summary=f"Pushed {target} to origin.",
    )


def _extract_pr_url(stdout: str, stderr: str) -> str | None:
    combined = f"{stdout}\n{stderr}"
    if match := _PR_URL_RE.search(combined):
        return match.group(0)
    if match := _ANY_URL_RE.search(stdout):
        return match.group(0)
    return None


@dataclass(frozen=True)
class GitActionOptions:
    """Optional arguments for `git_action`."""

    paths: Sequence[str] = ()
    message: str | None = None
    branch: str | None = None
    worktree_path: str | None = None
    base_branch: str | None = None
    title: str | None = None
    body: str | None = None
    draft: bool = False


_DEFAULT_ACTION_OPTIONS = GitActionOptions()


def _ensure_pr_upstream(root: Path, branch: str) -> _Ran | None:
    has_origin = _git(root, "remote", "get-url", "origin").ok
    has_upstream = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").ok
    if has_origin and not has_upstream:
        return _git(root, "push", "-u", "origin", branch, timeout=GIT_NETWORK_TIMEOUT_S)
    return None


def _run_gh_pr_create(root: Path, argv: list[str]) -> _Ran:
    try:
        done = subprocess.run(
            argv,
            cwd=root,
            env=_git_env(),
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_NETWORK_TIMEOUT_S,
            check=False,
        )
    except FileNotFoundError as error:
        raise GitOpError("GitHub CLI (`gh`) isn't installed on this computer.") from error
    except subprocess.TimeoutExpired as error:
        raise GitOpError(f"gh pr create took longer than {GIT_NETWORK_TIMEOUT_S:.0f}s.") from error
    return _Ran(done.returncode == 0, done.stdout, done.stderr)


def _create_pr(root: Path, options: GitActionOptions) -> CodeGitActionResult:
    gh_bin = shutil.which("gh") or shutil.which("gh", path=atlas_paths.PROGRAMS)
    if gh_bin is None:
        raise GitOpError("GitHub CLI (`gh`) isn't installed on this computer.")
    current = _current_branch(root)
    if current is None:
        raise GitOpError(
            "Cannot create a pull request from a detached HEAD: check out a branch first."
        )
    pr_title = (options.title or "").strip()
    if not pr_title:
        raise GitOpError("A pull request needs a title.")
    base = _valid_branch(root, options.base_branch) if (options.base_branch or "").strip() else None
    pushed = _ensure_pr_upstream(root, current)
    if pushed is not None and not pushed.ok:
        return CodeGitActionResult(
            ok=False, action="create_pr", branch=current, summary=_failure(pushed)
        )
    argv = [gh_bin, "pr", "create", "--title", pr_title, "--body", (options.body or "").strip()]
    if base:
        argv.extend(["--base", base])
    if options.draft:
        argv.append("--draft")
    ran = _run_gh_pr_create(root, argv)
    if not ran.ok:
        return CodeGitActionResult(
            ok=False, action="create_pr", branch=current, summary=_failure(ran)
        )
    url = _extract_pr_url(ran.stdout, ran.stderr)
    summary = (
        f"Created pull request for {current}: {url}"
        if url
        else f"Created pull request for {current}."
    )
    return CodeGitActionResult(
        ok=True, action="create_pr", branch=current, pr_url=url, summary=summary
    )


def _action_args(root: Path, action: CodeGitActionKind, rels: list[str], extra: str) -> list[str]:
    scope = rels or ["."]
    if action == "unstage" and _head(root) is None:
        return ["rm", "--cached", "-r", "-q", "--", *scope]  # nothing committed to restore from
    commands: dict[CodeGitActionKind, list[str]] = {
        "stage": ["add", "-A", "--", *scope],
        "unstage": ["restore", "--staged", "--", *scope],
        "revert": ["checkout", "--", *rels],
        "commit": ["commit", "-m", extra],
        "create_branch": ["checkout", "-b", extra],
        "checkout": ["checkout", extra, "--"],
    }
    return commands[action]


def _checked_extra(
    root: Path, action: CodeGitActionKind, rels: list[str], message: str | None, branch: str | None
) -> str:
    if action == "revert" and not rels:
        raise GitOpError("Name the files to revert: revert never discards the whole workspace.")
    if action == "commit":
        if not (message or "").strip():
            raise GitOpError("A commit needs a message.")
        return (message or "").strip()
    if action in ("create_branch", "checkout"):
        return _valid_branch(root, branch)
    return ""


def git_action(
    workspace: str,
    action: CodeGitActionKind,
    options: GitActionOptions = _DEFAULT_ACTION_OPTIONS,
) -> CodeGitActionResult:
    """Run one explicit git action (stage, unstage, revert, commit, create_branch, checkout,
    worktree_create, worktree_remove, push, create_pr). Raises GitOpError for a refused request;
    a git or gh failure comes back as `ok=False`."""
    root = _repo_root(workspace)
    if action == "worktree_create":
        return _worktree_create(
            root,
            branch=options.branch,
            worktree_path=options.worktree_path,
            base_branch=options.base_branch,
        )
    if action == "worktree_remove":
        return _worktree_remove(root, worktree_path=options.worktree_path)
    if action == "push":
        return _push(root, branch=options.branch, paths=options.paths)
    if action == "create_pr":
        return _create_pr(root, options)
    rels = [_inside(root, raw) for raw in options.paths]
    extra = _checked_extra(root, action, rels, options.message, options.branch)
    ran = _git(root, *_action_args(root, action, rels, extra))
    if not ran.ok:
        return CodeGitActionResult(ok=False, action=action, summary=_failure(ran))
    named = ", ".join(rels) if rels else "all changes"
    summaries: dict[str, str] = {
        "stage": f"Staged {named}.",
        "unstage": f"Unstaged {named}.",
        "revert": f"Reverted {named}.",
        "commit": "Committed.",
        "create_branch": f"Created and switched to {extra}.",
        "checkout": f"Switched to {extra}.",
    }
    current = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or None
    return CodeGitActionResult(
        ok=True,
        action=action,
        summary=summaries[action],
        commit_sha=_head(root) if action == "commit" else None,
        branch=current if action in ("create_branch", "checkout", "commit") else None,
    )


# --- repo discovery -----------------------------------------------------------------------


@dataclass(frozen=True)
class WorkspaceIdentity:
    """A workspace's real root, the branch checked out there (empty when detached or not a
    repository) and its repository's name (`owner/name` from `origin`, else its folder name)."""

    root: str
    branch: str
    repo: str


def workspace_identity(workspace: str) -> WorkspaceIdentity:
    """Check `workspace` is a folder on this computer and name its branch and repository."""
    try:
        root = resolve_workspace_root(workspace)
    except WorkspaceBoundaryError as error:
        raise GitOpError(str(error)) from error
    branch = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    # Split flag so `scripts/selected_tests.py` (`WORKING_FOLDER`) doesn't treat this
    # workspace-scoped `git -C` probe as walking the Atlas repo.
    top = _git(root, "rev-parse", "-".join(("--show", "toplevel")))
    repo_dir = Path(top.stdout.strip()) if top.ok and top.stdout.strip() else root
    return WorkspaceIdentity(
        root=str(root),
        branch=branch.stdout.strip() if branch.ok else "",
        repo=_origin_repo(repo_dir) or repo_dir.name,
    )


def _git_dir(folder: Path) -> Path | None:
    dot = folder / ".git"
    try:
        if dot.is_dir():
            return dot
        pointer = dot.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if pointer.startswith("gitdir:"):
        target = Path(pointer.removeprefix("gitdir:").strip())
        return target if target.is_absolute() else (folder / target).resolve()
    return None


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _common_dir(git_dir: Path) -> Path:
    pointer = _read(git_dir / "commondir").strip()
    return (git_dir / pointer).resolve() if pointer else git_dir


def _origin_repo(folder: Path) -> str:
    """`owner/name` from the folder's `origin` remote address, read from its git config without
    running git; empty when it has none."""
    git_dir = _git_dir(folder)
    if git_dir is None:
        return ""
    found = _ORIGIN_URL_RE.search(_read(_common_dir(git_dir) / "config"))
    if found is None:
        return ""
    address = found.group(1).removesuffix("/").removesuffix(".git")
    tail = re.split(r"[/:]", address)
    return "/".join(tail[-2:]) if len(tail) >= 2 and all(tail[-2:]) else ""


def head_branch(folder: Path) -> str:
    """The branch `.git/HEAD` names, read without running git; empty when detached or unreadable."""
    git_dir = _git_dir(folder)
    head = _read(git_dir / "HEAD").strip() if git_dir else ""
    return head.removeprefix("ref: refs/heads/") if head.startswith("ref: refs/heads/") else ""


def _repo_entry(folder: Path, last_used_at: float | None) -> CodeGitRepoEntry:
    return CodeGitRepoEntry(
        name=folder.name,
        path=str(folder),
        branch=head_branch(folder),
        repo=_origin_repo(folder),
        last_used_at=last_used_at,
    )


def _children(folder: Path) -> list[Path]:
    try:
        with os.scandir(folder) as entries:
            found: list[Path] = []
            for entry in entries:
                if len(found) >= _SCAN_DIR_ENTRIES:
                    break
                skip = entry.name.startswith(".") or entry.name in _SCAN_SKIP
                if not skip and entry.is_dir(follow_symlinks=False):
                    found.append(Path(entry.path))
            return sorted(found)
    except OSError:
        return []


def _scan(root: Path, depth: int = 2) -> list[Path]:
    if _git_dir(root) is not None:
        return [root]
    if depth == 0:
        return []
    return [repo for child in _children(root) for repo in _scan(child, depth - 1)]


def _scan_roots(root: str | None) -> list[Path]:
    if root is not None:
        return [Path(root).expanduser()]
    home = Path.home()
    return [home / each for each in _COMMON_FOLDERS if (home / each).is_dir()]


def discover_local_repos(
    root: str | None = None,
    recent: Sequence[tuple[str, float]] = (),
    limit: int = 50,
) -> list[CodeGitRepoEntry]:
    """Recently used workspaces (most recent first), then git repositories up to two folders
    below `root` (or the user's usual code folders), deduplicated by real path."""
    seen: set[str] = set()
    repos: list[CodeGitRepoEntry] = []

    def add(folder: Path, last_used_at: float | None) -> None:
        real = os.path.realpath(folder)
        if real in seen or len(repos) >= limit or not Path(real).is_dir():
            return
        seen.add(real)
        repos.append(_repo_entry(Path(real), last_used_at))

    for path, used_at in sorted(recent, key=lambda each: each[1], reverse=True):
        add(Path(path), used_at)
    for scan_root in _scan_roots(root):
        for folder in _scan(scan_root):
            add(folder, None)
    return repos
