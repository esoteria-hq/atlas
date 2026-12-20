"""Local git reads and explicit user-triggered git actions for Atlas Code workspaces.

Every call runs `git` as an argument list (never a shell) inside a validated workspace root, and
every path the user names must resolve strictly inside that workspace. Paths in results are
relative to the workspace (not the repository root) when the workspace is a repo subfolder.
Synchronous: async callers wrap these in `asyncio.to_thread`."""

import os
import re
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from atlas import paths as atlas_paths
from atlas.api.contracts import code_tools as _ct
from atlas.api.contracts.code_sessions import CodeGitRepoEntry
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
    ("HOME", "USER", "LOGNAME", "XDG_CONFIG_HOME", "SSH_AUTH_SOCK", "GIT_SSH_COMMAND")
    + ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")
    + ("GH_TOKEN", "GITHUB_TOKEN", "GH_HOST", "GH_CONFIG_DIR")
)
_PR_URL_RE = re.compile(r"https?://\S+/pull/\d+")
_ANY_URL_RE = re.compile(r"https?://\S+")
_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")
_HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_COMMON_FOLDERS = ("code", "Code", "src", "dev", "Developer", "projects", "Projects") + (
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


def _run_cmd(root: Path, argv: Sequence[str], *, timeout: float, stdin: str | None = None) -> _Ran:
    env = {
        **atlas_paths.program_environment(),
        **{k: v for k in _GIT_PASSTHROUGH_ENV if (v := os.environ.get(k)) is not None},
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "LC_ALL": "C",
    }
    try:
        done = subprocess.run(
            argv,
            cwd=root,
            env=env,
            input=stdin,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as error:
        raise GitOpError(f"{argv[0]} isn't installed on this computer.") from error
    except subprocess.TimeoutExpired as error:
        label = " ".join(argv[:2]) if len(argv) > 1 else argv[0]
        raise GitOpError(f"{label} took longer than {timeout:.0f}s.") from error
    return _Ran(done.returncode == 0, done.stdout, done.stderr)


def _git(root: Path, *args: str, timeout: float = GIT_TIMEOUT_S, stdin: str | None = None) -> _Ran:
    argv = ["git", "-c", "core.quotePath=false", "-c", "color.ui=never", *args]
    return _run_cmd(root, argv, timeout=timeout, stdin=stdin)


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


def _parse_branch_header(header: str) -> tuple[str | None, int, int]:
    text = header.removeprefix("## ")
    for unborn in ("No commits yet on ", "Initial commit on "):
        if text.startswith(unborn):
            return text.removeprefix(unborn).strip() or None, 0, 0
    name, _, tracking = text.partition(" [")
    branch = name.split("...", 1)[0].strip()
    detached = branch.startswith("HEAD (no branch)") or not branch
    ahead, behind = _AHEAD_RE.search(tracking), _BEHIND_RE.search(tracking)
    return (
        None if detached else branch,
        int(ahead.group(1)) if ahead else 0,
        int(behind.group(1)) if behind else 0,
    )


_LETTERS: Mapping[str, _ct.CodeGitFileStatus] = {
    "M": "M",
    "A": "A",
    "D": "D",
    "R": "R",
    "C": "C",
    "U": "U",
    "T": "T",
}


def _status_entries(raw: str, prefix: str) -> list[_ct.CodeGitFileEntry]:
    parts = raw.split("\0")
    files: list[_ct.CodeGitFileEntry] = []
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
        st: _ct.CodeGitFileStatus = (
            "??"
            if untracked
            else (
                "U"
                if "U" in (x, y) or (x == y and x in "AD")
                else _LETTERS.get(x if x != " " else y, "M")
            )
        )
        files.append(
            _ct.CodeGitFileEntry(
                path=path.removeprefix(prefix),
                status=st,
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


def git_status(workspace: str) -> _ct.CodeGitStatusResult:
    """Branch, HEAD, ahead/behind and per-file staged/unstaged/untracked status with line counts."""
    root = _repo_root(workspace)
    prefix = _git(root, "rev-parse", "--show-prefix").stdout.strip()
    ran = _git(root, "status", "--porcelain=v1", "-b", "-z", "--untracked-files=all", "--", ".")
    if not ran.ok:
        raise GitOpError(_failure(ran))
    hdr = ran.stdout.split("\0", 1)[0]
    br, ahead, behind = _parse_branch_header(hdr) if hdr.startswith("## ") else (None, 0, 0)
    staged, unstaged = _numstat(root, cached=True), _numstat(root, cached=False)
    files: list[_ct.CodeGitFileEntry] = []
    for f in _status_entries(ran.stdout, prefix):
        if f.untracked:
            added, removed = _counted_lines(root / f.path), 0
        else:
            a, b = staged.get(f.path, (0, 0)), unstaged.get(f.path, (0, 0))
            added, removed = a[0] + b[0], a[1] + b[1]
        files.append(f.model_copy(update={"added": added, "removed": removed}))
    return _ct.CodeGitStatusResult(
        root=str(root),
        branch=br,
        head=_head(root),
        ahead=ahead,
        behind=behind,
        dirty=bool(files),
        files=files,
    )


def git_diff(
    workspace: str, *, path: str | None = None, staged: bool = False
) -> _ct.CodeGitDiffResult:
    """Unified diff of the workspace (or one file), unstaged or staged, bounded at 200k chars."""
    root = _repo_root(workspace)
    rel = _inside(root, path) if path is not None else None
    base = ["diff", "--no-color", "--no-ext-diff"]
    untracked = rel is not None and not staged and (root / rel).is_file()
    if (
        untracked
        and rel is not None
        and not _git(root, "ls-files", "--error-unmatch", "--", rel).ok
    ):
        text = _git(root, *base, "--no-index", "--", os.devnull, rel).stdout
    else:
        ran = _git(root, *base, "--relative", *(["--cached"] if staged else []), "--", rel or ".")
        if not ran.ok:
            raise GitOpError(_failure(ran))
        text = ran.stdout
    lines = text.splitlines()
    added = sum(1 for ln in lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in lines if ln.startswith("-") and not ln.startswith("---"))
    truncated = len(text) > MAX_DIFF_CHARS
    shown = text[:MAX_DIFF_CHARS] if truncated else text
    return _ct.CodeGitDiffResult(
        root=str(root), diff=shown, added=added, removed=removed, truncated=truncated
    )


def _worktree_entries(raw: str) -> list[_ct.CodeGitWorktreeEntry]:
    entries: list[_ct.CodeGitWorktreeEntry] = []
    for block in raw.strip().split("\n\n"):
        fields = {k: v for line in block.splitlines() if line for k, _, v in [line.partition(" ")]}
        if "worktree" not in fields:
            continue
        br = fields.get("branch")
        entries.append(
            _ct.CodeGitWorktreeEntry(
                path=fields["worktree"],
                branch=br.removeprefix("refs/heads/") if br else None,
                head=fields.get("HEAD") or None,
                is_main=not entries,
                is_bare="bare" in fields,
            )
        )
    return entries


def git_worktrees(workspace: str) -> _ct.CodeGitWorktreesResult:
    """The repository's worktrees (the main one first) and its local branch names."""
    root = _repo_root(workspace)
    listed = _git(root, "worktree", "list", "--porcelain")
    branches = _git(root, "branch", "--format=%(refname:short)")
    return _ct.CodeGitWorktreesResult(
        root=str(root),
        worktrees=_worktree_entries(listed.stdout) if listed.ok else [],
        branches=[line.strip() for line in branches.stdout.splitlines() if line.strip()],
    )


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


def _worktree_destination(root: Path, branch: str, worktree_path: str | None) -> Path:
    top = _git(root, "rev-parse", "-".join(("--show", "toplevel")))
    repo_top = Path(top.stdout.strip()).resolve() if top.ok and top.stdout.strip() else root
    raw = (worktree_path or "").strip()
    if raw:
        if raw.startswith("-"):
            raise GitOpError(f"{raw!r} isn't a valid worktree path.")
        cand = Path(raw).expanduser()
        dest = cand.resolve() if cand.is_absolute() else (repo_top.parent / cand).resolve()
    else:
        safe = _SAFE_SEGMENT_RE.sub("-", branch).strip("-.") or "worktree"
        dest = (repo_top.parent / f"{repo_top.name}-{safe}").resolve()
    if dest in (dest.parent, repo_top, repo_top.parent):
        raise GitOpError(f"Refusing worktree path {dest}: pick a dedicated folder.")
    if dest.exists():
        raise GitOpError(f"Worktree path already exists: {dest}.")
    return dest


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
    patch: str | None = None


_DEFAULT_ACTION_OPTIONS = GitActionOptions()


def _ok(
    action: _ct.CodeGitActionKind,
    summary: str,
    *,
    branch: str | None = None,
    wt: str | None = None,
    sha: str | None = None,
) -> _ct.CodeGitActionResult:
    return _ct.CodeGitActionResult(
        ok=True, action=action, summary=summary, branch=branch, worktree_path=wt, commit_sha=sha
    )


def _fail(
    action: _ct.CodeGitActionKind, ran: _Ran, branch: str | None = None
) -> _ct.CodeGitActionResult:
    return _ct.CodeGitActionResult(ok=False, action=action, branch=branch, summary=_failure(ran))


def _worktree_create(root: Path, options: GitActionOptions) -> _ct.CodeGitActionResult:
    name = _valid_branch(root, options.branch)
    base = _valid_branch(root, options.base_branch) if (options.base_branch or "").strip() else None
    dest = _worktree_destination(root, name, options.worktree_path)
    exists = _git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{name}").ok
    args = (
        ["worktree", "add", str(dest), name]
        if exists
        else ["worktree", "add", "-b", name, str(dest), *([base] if base else [])]
    )
    ran = _git(root, *args)
    if not ran.ok:
        return _fail("worktree_create", ran)
    res = str(dest.resolve())
    return _ok("worktree_create", f"Created worktree for {name} at {res}.", branch=name, wt=res)


def _match_worktree(entries: list[_ct.CodeGitWorktreeEntry], raw: str) -> _ct.CodeGitWorktreeEntry:
    real = os.path.realpath(Path(raw).expanduser())
    matched = next((e for e in entries if os.path.realpath(e.path) == real), None)
    if matched is None:
        raise GitOpError(f"{raw!r} isn't an attached worktree of this repository.")
    return matched


def _worktree_remove(root: Path, options: GitActionOptions) -> _ct.CodeGitActionResult:
    raw = (options.worktree_path or "").strip()
    if not raw:
        raise GitOpError("Name the worktree_path to remove.")
    listed = _git(root, "worktree", "list", "--porcelain")
    if not listed.ok:
        return _fail("worktree_remove", listed)
    m = _match_worktree(_worktree_entries(listed.stdout), raw)
    if m.is_main:
        raise GitOpError("Refusing to remove the main worktree.")
    ran = _git(root, "worktree", "remove", m.path)
    if not ran.ok:
        return _fail("worktree_remove", ran)
    return _ok("worktree_remove", f"Removed worktree {m.path}.", branch=m.branch, wt=m.path)


def _push(root: Path, options: GitActionOptions) -> _ct.CodeGitActionResult:
    raw_branch = (options.branch or "").strip()
    if raw_branch.startswith("-") or any(p.strip().startswith("-") for p in options.paths):
        raise GitOpError("Force-push or flag arguments aren't allowed on push.")
    target = _valid_branch(root, raw_branch) if raw_branch else _current_branch(root)
    if target is None:
        raise GitOpError("Cannot push from a detached HEAD: check out a branch first.")
    ran = _git(root, "push", "-u", "origin", target, timeout=GIT_NETWORK_TIMEOUT_S)
    return (
        _fail("push", ran, target)
        if not ran.ok
        else _ok("push", f"Pushed {target} to origin.", branch=target)
    )


def _checked_patch_path(root: Path, raw_path: str, prefix: str) -> str | None:
    part = raw_path.split("\t", 1)[0].strip()
    if part == "/dev/null":
        return None
    if not part or part.startswith('"'):
        raise GitOpError(f"Invalid patch target path: {part!r}.")
    c = part.removeprefix(prefix) if part.startswith(prefix) else part
    if not c or c[0] in "/\\-" or "\\" in c or Path(c).is_absolute() or ".." in Path(c).parts:
        raise GitOpError(f"Patch target {part!r} escapes the workspace.")
    return _inside(root, c)


def _step_hunk_budget(line: str, old_rem: int, new_rem: int) -> tuple[int, int]:
    if line.startswith("+"):
        return old_rem, max(0, new_rem - 1)
    if line.startswith("-"):
        return max(0, old_rem - 1), new_rem
    if line.startswith("\\"):
        return old_rem, new_rem
    return max(0, old_rem - 1), max(0, new_rem - 1)


def _header_target(root: Path, line: str) -> tuple[str | None, str | None]:
    if line.startswith("--- "):
        return "minus", _checked_patch_path(root, line[4:], "a/")
    if line.startswith("+++ "):
        return "plus", _checked_patch_path(root, line[4:], "b/")
    if line.startswith(("rename from ", "rename to ", "copy from ", "copy to ")):
        return "meta", _checked_patch_path(root, line.split(" ", 2)[2], "")
    return None, None


def _validate_patch(root: Path, patch: str | None) -> tuple[str, list[str]]:
    raw = patch or ""
    if not raw.strip() or "\0" in raw:
        raise GitOpError("Provide a valid unified diff patch to revert.")
    lines = raw.splitlines()
    if not next((ln for ln in lines if ln.strip()), "").startswith(("diff --git ", "--- ")):
        raise GitOpError("Patch must start with valid unified diff headers.")
    seen: set[str] = set()
    targets: list[str] = []
    old_rem = new_rem = 0
    for line in lines:
        if old_rem > 0 or new_rem > 0:
            old_rem, new_rem = _step_hunk_budget(line, old_rem, new_rem)
        elif match := _HUNK_HEADER_RE.match(line):
            seen.add("hunk")
            old_rem = int(match.group(2)) if match.group(2) is not None else 1
            new_rem = int(match.group(4)) if match.group(4) is not None else 1
        elif (pair := _header_target(root, line))[0] is not None:
            seen.add(pair[0])
            if pair[1] is not None:
                targets.append(pair[1])
    if not {"minus", "plus", "hunk"}.issubset(seen) or not targets:
        raise GitOpError("Patch must include valid ---/+++ headers, target paths, and a @@ hunk.")
    return (raw if raw.endswith("\n") else f"{raw}\n"), list(dict.fromkeys(targets))


def _revert_hunk(root: Path, options: GitActionOptions) -> _ct.CodeGitActionResult:
    text, targets = _validate_patch(root, options.patch)
    prefix = _git(root, "rev-parse", "--show-prefix").stdout.strip().rstrip("/")
    dir_args = ["--directory", prefix] if prefix else []
    ran = _git(root, "apply", "--reverse", "--unidiff-zero", *dir_args, "-", stdin=text)
    if not ran.ok:
        raise GitOpError(f"Could not revert hunk: {_failure(ran)}")
    return _ok("revert_hunk", f"Reverted hunk in {', '.join(targets)}.")


def _require_clean_worktree(folder: Path, label: str) -> None:
    status = _git(folder, "status", "--porcelain")
    if not status.ok or status.stdout.strip():
        raise GitOpError(f"{label} has uncommitted changes; commit or discard them before merging.")


def _target_for_merge(
    root: Path,
    entries: list[_ct.CodeGitWorktreeEntry],
    branch: str | None,
    worktree_path: str | None,
) -> tuple[str, _ct.CodeGitWorktreeEntry | None]:
    raw_wt = (worktree_path or "").strip()
    if raw_wt:
        matched = _match_worktree(entries, raw_wt)
        if matched.is_main:
            raise GitOpError("Refusing to merge the main worktree into itself.")
        return _valid_branch(root, (branch or "").strip() or matched.branch), matched
    name = _valid_branch(root, branch)
    return name, next((entry for entry in entries if entry.branch == name), None)


def _resolve_merge_worktree(
    root: Path, branch: str | None, worktree_path: str | None
) -> tuple[Path, str, str]:
    listed = _git(root, "worktree", "list", "--porcelain")
    if not listed.ok:
        raise GitOpError(_failure(listed))
    entries = _worktree_entries(listed.stdout)
    main_wt = next((entry for entry in entries if entry.is_main and not entry.is_bare), None)
    if main_wt is None:
        raise GitOpError("Could not locate the main worktree for this repository.")
    main_path = Path(main_wt.path).resolve()
    main_branch = main_wt.branch or _current_branch(main_path)
    if not main_branch:
        raise GitOpError("Main worktree is on a detached HEAD; check out a branch first.")
    target_branch, target_wt = _target_for_merge(root, entries, branch, worktree_path)
    if target_branch == main_branch or (target_wt is not None and target_wt.is_main):
        raise GitOpError(f"Refusing to merge {target_branch!r} into itself.")
    if not _git(main_path, "show-ref", "--verify", "--quiet", f"refs/heads/{target_branch}").ok:
        raise GitOpError(f"Branch {target_branch!r} does not exist.")
    if target_wt is not None:
        _require_clean_worktree(Path(target_wt.path), f"Worktree for {target_branch}")
    _require_clean_worktree(main_path, f"Main worktree ({main_branch})")
    return main_path, main_branch, target_branch


def _merge_worktree(root: Path, options: GitActionOptions) -> _ct.CodeGitActionResult:
    main_path, main_br, target_br = _resolve_merge_worktree(
        root, options.branch, options.worktree_path
    )
    msg = f"Merge branch '{target_br}' into {main_br}"
    ran = _git(main_path, "merge", "--no-ff", "-m", msg, target_br)
    if not ran.ok:
        unmerged = _git(main_path, "diff", "--name-only", "--diff-filter=U")
        conflicts = [line.strip() for line in unmerged.stdout.splitlines() if line.strip()]
        if conflicts or _git(main_path, "rev-parse", "--verify", "--quiet", "MERGE_HEAD").ok:
            _git(main_path, "merge", "--abort")
        if conflicts:
            raise GitOpError(
                f"Merge conflict merging {target_br} into {main_br} in "
                f"{', '.join(conflicts)}. Merge was aborted cleanly."
            )
        raise GitOpError(f"Failed to merge {target_br} into {main_br}: {_failure(ran)}")
    msg_ok = f"Merged {target_br} into {main_br}."
    return _ok("merge_worktree", msg_ok, branch=target_br, wt=str(main_path), sha=_head(main_path))


def _create_pr(root: Path, options: GitActionOptions) -> _ct.CodeGitActionResult:
    gh_bin = shutil.which("gh") or shutil.which("gh", path=atlas_paths.PROGRAMS)
    if gh_bin is None:
        raise GitOpError("GitHub CLI (`gh`) isn't installed on this computer.")
    current = _current_branch(root)
    if current is None:
        raise GitOpError("Cannot create a pull request from a detached HEAD: check out a branch.")
    pr_title = (options.title or "").strip()
    if not pr_title:
        raise GitOpError("A pull request needs a title.")
    base = _valid_branch(root, options.base_branch) if (options.base_branch or "").strip() else None
    no_up = not _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").ok
    if _git(root, "remote", "get-url", "origin").ok and no_up:
        pushed = _git(root, "push", "-u", "origin", current, timeout=GIT_NETWORK_TIMEOUT_S)
        if not pushed.ok:
            return _fail("create_pr", pushed, current)
    argv = [gh_bin, "pr", "create", "--title", pr_title, "--body", (options.body or "").strip()]
    argv.extend(["--base", base] if base else [])
    argv.extend(["--draft"] if options.draft else [])
    ran = _run_cmd(root, argv, timeout=GIT_NETWORK_TIMEOUT_S)
    if not ran.ok:
        return _fail("create_pr", ran, current)
    m = _PR_URL_RE.search(f"{ran.stdout}\n{ran.stderr}") or _ANY_URL_RE.search(ran.stdout)
    url = m.group(0) if m else None
    msg = (
        f"Created pull request for {current}: {url}"
        if url
        else f"Created pull request for {current}."
    )
    return _ct.CodeGitActionResult(
        ok=True, action="create_pr", branch=current, pr_url=url, summary=msg
    )


_SPECIAL_ACTIONS: dict[
    _ct.CodeGitActionKind, Callable[[Path, GitActionOptions], _ct.CodeGitActionResult]
] = {
    "revert_hunk": _revert_hunk,
    "merge_worktree": _merge_worktree,
    "worktree_create": _worktree_create,
    "worktree_remove": _worktree_remove,
    "push": _push,
    "create_pr": _create_pr,
}


def _action_args(
    root: Path, action: _ct.CodeGitActionKind, rels: list[str], extra: str
) -> list[str]:
    scope = rels or ["."]
    if action == "unstage" and _head(root) is None:
        return ["rm", "--cached", "-r", "-q", "--", *scope]  # nothing committed to restore from
    return {
        "stage": ["add", "-A", "--", *scope],
        "unstage": ["restore", "--staged", "--", *scope],
        "revert": ["checkout", "--", *rels],
        "commit": ["commit", "-m", extra],
        "create_branch": ["checkout", "-b", extra],
        "checkout": ["checkout", extra, "--"],
    }[action]


def _checked_extra(
    root: Path, action: _ct.CodeGitActionKind, rels: list[str], options: GitActionOptions
) -> str:
    if action == "revert" and not rels:
        raise GitOpError("Name the files to revert: revert never discards the whole workspace.")
    if action == "commit":
        msg = (options.message or "").strip()
        if not msg:
            raise GitOpError("A commit needs a message.")
        return msg
    return _valid_branch(root, options.branch) if action in ("create_branch", "checkout") else ""


def git_action(
    workspace: str,
    action: _ct.CodeGitActionKind,
    options: GitActionOptions = _DEFAULT_ACTION_OPTIONS,
) -> _ct.CodeGitActionResult:
    """Run one explicit git action. Raises GitOpError for a refused or conflicted request;
    other git or gh failures come back as `ok=False`."""
    root = _repo_root(workspace)
    if (special := _SPECIAL_ACTIONS.get(action)) is not None:
        return special(root, options)
    rels = [_inside(root, raw) for raw in options.paths]
    extra = _checked_extra(root, action, rels, options)
    ran = _git(root, *_action_args(root, action, rels, extra))
    if not ran.ok:
        return _fail(action, ran)
    named = ", ".join(rels) if rels else "all changes"
    summary = {
        "stage": f"Staged {named}.",
        "unstage": f"Unstaged {named}.",
        "revert": f"Reverted {named}.",
        "commit": "Committed.",
        "create_branch": f"Created and switched to {extra}.",
        "checkout": f"Switched to {extra}.",
    }[action]
    current = _git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip() or None
    return _ok(
        action,
        summary,
        sha=_head(root) if action == "commit" else None,
        branch=current if action in ("create_branch", "checkout", "commit") else None,
    )


# --- repo discovery -----------------------------------------------------------------------


@dataclass(frozen=True)
class WorkspaceIdentity:
    """A workspace's real root, checked-out branch (empty when detached), and repo name."""

    root: str
    branch: str
    repo: str


def workspace_identity(workspace: str) -> WorkspaceIdentity:
    """Check `workspace` is a folder on this computer and name its branch and repository."""
    try:
        root = resolve_workspace_root(workspace)
    except WorkspaceBoundaryError as error:
        raise GitOpError(str(error)) from error
    br = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    # Split flag so `scripts/selected_tests.py` (`WORKING_FOLDER`) skips this workspace probe.
    top = _git(root, "rev-parse", "-".join(("--show", "toplevel")))
    repo_dir = Path(top.stdout.strip()) if top.ok and top.stdout.strip() else root
    return WorkspaceIdentity(
        root=str(root),
        branch=br.stdout.strip() if br.ok else "",
        repo=_origin_repo(repo_dir) or repo_dir.name,
    )


def _git_dir(folder: Path) -> Path | None:
    dot = folder / ".git"
    try:
        if dot.is_dir():
            return dot
        ptr = dot.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not ptr.startswith("gitdir:"):
        return None
    t = Path(ptr.removeprefix("gitdir:").strip())
    return t if t.is_absolute() else (folder / t).resolve()


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _origin_repo(folder: Path) -> str:
    """`owner/name` from `origin` remote in git config without running git."""
    git_dir = _git_dir(folder)
    if git_dir is None:
        return ""
    ptr = _read(git_dir / "commondir").strip()
    found = _ORIGIN_URL_RE.search(_read(((git_dir / ptr).resolve() if ptr else git_dir) / "config"))
    if found is None:
        return ""
    tail = re.split(r"[/:]", found.group(1).removesuffix("/").removesuffix(".git"))
    return "/".join(tail[-2:]) if len(tail) >= 2 and all(tail[-2:]) else ""


def head_branch(folder: Path) -> str:
    """The branch `.git/HEAD` names, read without running git; empty when detached or unreadable."""
    git_dir = _git_dir(folder)
    head = _read(git_dir / "HEAD").strip() if git_dir else ""
    return head.removeprefix("ref: refs/heads/") if head.startswith("ref: refs/heads/") else ""


def _scan(root: Path, depth: int = 2) -> list[Path]:
    if _git_dir(root) is not None:
        return [root]
    if depth == 0:
        return []
    try:
        with os.scandir(root) as entries:
            dirs = sorted(
                Path(e.path)
                for _, e in zip(range(_SCAN_DIR_ENTRIES), entries, strict=False)
                if not (e.name.startswith(".") or e.name in _SCAN_SKIP)
                and e.is_dir(follow_symlinks=False)
            )
    except OSError:
        return []
    return [repo for child in dirs for repo in _scan(child, depth - 1)]


def discover_local_repos(
    root: str | None = None,
    recent: Sequence[tuple[str, float]] = (),
    limit: int = 50,
) -> list[CodeGitRepoEntry]:
    """Recently used workspaces first, then git repos up to two folders below `root`."""
    seen: set[str] = set()
    repos: list[CodeGitRepoEntry] = []

    def add(folder: Path, used_at: float | None) -> None:
        real = os.path.realpath(folder)
        if real in seen or len(repos) >= limit or not Path(real).is_dir():
            return
        seen.add(real)
        p = Path(real)
        repos.append(
            CodeGitRepoEntry(
                name=p.name,
                path=real,
                branch=head_branch(p),
                repo=_origin_repo(p),
                last_used_at=used_at,
            )
        )

    for path, used_at in sorted(recent, key=lambda each: each[1], reverse=True):
        add(Path(path), used_at)
    home = Path.home()
    roots = (
        [Path(root).expanduser()]
        if root is not None
        else [home / f for f in _COMMON_FOLDERS if (home / f).is_dir()]
    )
    for scan_root in roots:
        for folder in _scan(scan_root):
            add(folder, None)
    return repos
