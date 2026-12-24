"""Local GitHub PR, CI check, and review-thread operations backed by `gh` CLI.

Every command runs `git` or `gh` as an argument list (`shell=False`) inside a validated workspace
root. Synchronous: async RPC handlers wrap calls in `asyncio.to_thread`."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, cast

from atlas import paths as atlas_paths
from atlas.api.contracts.code_pr import (
    CodePrCheckBucket,
    CodePrCheckRun,
    CodePrCreateResult,
    CodePrInfo,
    CodePrMergeMethod,
    CodePrMergeResult,
    CodePrReplyResult,
    CodePrResolveThreadResult,
    CodePrReviewComment,
    CodePrReviewThread,
    CodePrState,
    CodePrStatusResult,
)
from atlas.tools.code_local_exec import WorkspaceBoundaryError, resolve_workspace_root

PR_TIMEOUT_S = 30.0
PR_LOG_TIMEOUT_S = 15.0
PR_NETWORK_TIMEOUT_S = 60.0
MAX_FAILED_LOG_RUNS = 3
MAX_FAILED_LOG_CHARS = 4_000

_PASSTHROUGH_ENV = (
    "HOME",
    "USER",
    "LOGNAME",
    "XDG_CONFIG_HOME",
    "SSH_AUTH_SOCK",
    "GIT_SSH_COMMAND",
    "GIT_AUTHOR_NAME",
    "GIT_AUTHOR_EMAIL",
    "GIT_COMMITTER_NAME",
    "GIT_COMMITTER_EMAIL",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GH_HOST",
    "GH_CONFIG_DIR",
)
_PR_VIEW_FIELDS = (
    "number,title,body,state,isDraft,url,headRefName,baseRefName,"
    "mergeable,reviewDecision,statusCheckRollup"
)
_PR_URL_RE = re.compile(r"https?://[^/\s]+/([^/\s]+)/([^/\s]+)/pull/(\d+)")
_ANY_URL_RE = re.compile(r"https?://\S+")
_RUN_ID_RE = re.compile(r"/actions/runs/(\d+)")
_JOB_ID_RE = re.compile(r"/actions/runs/\d+/job/(\d+)")
_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_FAIL_STATES = frozenset({"FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ERROR", "ACTION_REQUIRED"})
_PASS_STATES = frozenset({"SUCCESS"})
_NEUTRAL_STATES = frozenset({"SKIPPED", "NEUTRAL", "STALE", "CANCELLED"})

_THREADS_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      reviewThreads(first: 50) {
        nodes {
          id
          path
          line
          originalLine
          isResolved
          isOutdated
          comments(first: 20) {
            nodes {
              id
              body
              createdAt
              url
              author { login }
            }
          }
        }
      }
    }
  }
}
""".strip()

_REPLY_MUTATION = """
mutation($threadId: ID!, $body: String!) {
  addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: $threadId, body: $body}) {
    comment { id url }
  }
}
""".strip()

_RESOLVE_MUTATION = """
mutation($threadId: ID!) {
  resolveReviewThread(input: {threadId: $threadId}) {
    thread { id isResolved }
  }
}
""".strip()

_UNRESOLVE_MUTATION = """
mutation($threadId: ID!) {
  unresolveReviewThread(input: {threadId: $threadId}) {
    thread { id isResolved }
  }
}
""".strip()

type JsonObj = dict[str, object]


class PrOpError(ValueError):
    """A refused or failed pull request operation; the message explains why in plain words."""


@dataclass(frozen=True)
class _Ran:
    ok: bool
    stdout: str
    stderr: str


@dataclass(frozen=True)
class _PrContext:
    root: Path
    gh: str
    branch: str
    base_branch: str
    repo: str


def _as_obj(value: object) -> JsonObj:
    return cast(JsonObj, value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _opt_text(value: object) -> str | None:
    cleaned = _text(value)
    return cleaned or None


def _gh_bin() -> str | None:
    return shutil.which("gh") or shutil.which("gh", path=atlas_paths.PROGRAMS)


def _require_gh() -> str:
    gh = _gh_bin()
    if gh is None:
        raise PrOpError("GitHub CLI (`gh`) isn't installed on this computer.")
    return gh


def _run_cmd(root: Path, argv: Sequence[str], *, timeout: float) -> _Ran:
    env = {
        **atlas_paths.program_environment(),
        **{k: v for k in _PASSTHROUGH_ENV if (v := os.environ.get(k)) is not None},
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "GH_PROMPT_DISABLED": "1",
        "NO_COLOR": "1",
        "LC_ALL": "C",
    }
    try:
        done = subprocess.run(
            argv,
            cwd=root,
            env=env,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as error:
        raise PrOpError(f"{argv[0]} isn't installed on this computer.") from error
    except subprocess.TimeoutExpired as error:
        label = " ".join(argv[:2]) if len(argv) > 1 else argv[0]
        raise PrOpError(f"{label} took longer than {timeout:.0f}s.") from error
    return _Ran(done.returncode == 0, done.stdout, done.stderr)


def _git(root: Path, *args: str, timeout: float = PR_TIMEOUT_S) -> _Ran:
    return _run_cmd(root, ["git", "-c", "color.ui=never", *args], timeout=timeout)


def _failure_line(ran: _Ran, fallback: str) -> str:
    lines = [line.strip() for line in (ran.stderr or ran.stdout).splitlines() if line.strip()]
    return lines[-1] if lines else fallback


def _resolve_repo_root(workspace: str) -> Path | None:
    try:
        root = resolve_workspace_root(workspace)
    except WorkspaceBoundaryError:
        return None
    if not _git(root, "rev-parse", "--is-inside-work-tree").ok:
        return None
    return root


def _require_repo_root(workspace: str) -> Path:
    try:
        root = resolve_workspace_root(workspace)
    except WorkspaceBoundaryError as error:
        raise PrOpError(str(error)) from error
    if not _git(root, "rev-parse", "--is-inside-work-tree").ok:
        raise PrOpError(f"{root} isn't inside a git repository.")
    return root


def _current_branch(root: Path) -> str | None:
    ran = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    return ran.stdout.strip() if ran.ok and ran.stdout.strip() else None


def _default_base_branch(root: Path) -> str:
    head = _git(root, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
    if head.ok and head.stdout.strip():
        return head.stdout.strip().removeprefix("origin/")
    for candidate in ("main", "master"):
        if (
            _git(root, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{candidate}").ok
            or _git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{candidate}").ok
        ):
            return candidate
    return "main"


def _origin_repo(root: Path) -> str | None:
    ran = _git(root, "remote", "get-url", "origin")
    if not ran.ok or not ran.stdout.strip():
        return None
    url = ran.stdout.strip().removesuffix("/").removesuffix(".git")
    parts = [segment for segment in re.split(r"[/:]", url) if segment]
    return f"{parts[-2]}/{parts[-1]}" if len(parts) >= 2 else None


def _valid_branch(root: Path, raw: str) -> str:
    name = raw.strip()
    if not name or name.startswith("-") or not _git(root, "check-ref-format", "--branch", name).ok:
        raise PrOpError(f"{raw!r} isn't a valid branch name.")
    return name


def _is_auth_error(text: str) -> bool:
    lower = text.lower()
    return any(
        needle in lower
        for needle in (
            "gh auth login",
            "not logged into",
            "authentication failed",
            "http 401",
            "requires authentication",
        )
    )


def _is_no_pr_error(text: str) -> bool:
    lower = text.lower()
    return any(
        needle in lower
        for needle in (
            "no pull requests found",
            "could not resolve to a pullrequest",
            "no pull request found",
        )
    )


def _pr_state(raw_state: str, *, is_draft: bool) -> CodePrState:
    upper = raw_state.upper()
    if upper == "MERGED":
        return "merged"
    if upper == "CLOSED":
        return "closed"
    return "draft" if is_draft else "open"


def _check_bucket(state: str, conclusion: str | None) -> CodePrCheckBucket:
    verdict = (conclusion or state or "").upper()
    if verdict in _FAIL_STATES:
        return "fail"
    if verdict in _PASS_STATES:
        return "pass"
    if verdict in _NEUTRAL_STATES:
        return "neutral"
    return "pending"


def _parse_checks(raw_checks: object) -> list[CodePrCheckRun]:
    checks: list[CodePrCheckRun] = []
    for raw_entry in _as_list(raw_checks):
        entry = _as_obj(raw_entry)
        name = _text(entry.get("name")) or _text(entry.get("context"))
        if not name:
            continue
        raw_state = (_text(entry.get("status")) or _text(entry.get("state"))).upper()
        conclusion_raw = _opt_text(entry.get("conclusion"))
        conclusion = conclusion_raw.upper() if conclusion_raw else None
        details_url = _opt_text(entry.get("detailsUrl")) or _opt_text(entry.get("targetUrl"))
        workflow = _text(entry.get("workflowName"))
        checks.append(
            CodePrCheckRun(
                name=name,
                state=_check_bucket(raw_state, conclusion),
                conclusion=conclusion or raw_state or "PENDING",
                workflow=workflow,
                details_url=details_url,
            )
        )
    return checks


def _log_target_of(check: CodePrCheckRun) -> tuple[str, list[str]] | None:
    if not check.details_url:
        return None
    if job_match := _JOB_ID_RE.search(check.details_url):
        job_id = job_match.group(1)
        return (f"job:{job_id}", ["run", "view", "--job", job_id, "--log-failed"])
    if run_match := _RUN_ID_RE.search(check.details_url):
        run_id = run_match.group(1)
        return (f"run:{run_id}", ["run", "view", run_id, "--log-failed"])
    return None


def _clean_log_excerpt(raw: str) -> str | None:
    cleaned = _ANSI_RE.sub("", raw).strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_FAILED_LOG_CHARS:
        cleaned = f"...(truncated)\n{cleaned[-MAX_FAILED_LOG_CHARS:]}"
    return cleaned


def _failed_log_targets(checks: Sequence[CodePrCheckRun]) -> list[tuple[str, list[str]]]:
    targets: list[tuple[str, list[str]]] = []
    seen: set[str] = set()
    for check in checks:
        target = _log_target_of(check) if check.state == "fail" else None
        if target and target[0] not in seen:
            seen.add(target[0])
            targets.append(target)
            if len(targets) >= MAX_FAILED_LOG_RUNS:
                break
    return targets


def _fetch_failed_log(root: Path, gh: str, args: Sequence[str]) -> str | None:
    try:
        ran = _run_cmd(root, [gh, *args], timeout=PR_LOG_TIMEOUT_S)
    except PrOpError:
        return None
    return _clean_log_excerpt(ran.stdout if ran.ok else ran.stderr)


def _attach_failed_logs(root: Path, gh: str, checks: list[CodePrCheckRun]) -> list[CodePrCheckRun]:
    targets = _failed_log_targets(checks)
    if not targets:
        return checks
    logs_by_key = {
        key: excerpt
        for key, args in targets
        if (excerpt := _fetch_failed_log(root, gh, args)) is not None
    }
    if not logs_by_key:
        return checks
    return [
        check.model_copy(update={"failed_log": logs_by_key[target[0]]})
        if check.state == "fail" and (target := _log_target_of(check)) and target[0] in logs_by_key
        else check
        for check in checks
    ]


def _parse_review_threads(payload: JsonObj) -> list[CodePrReviewThread]:
    data = _as_obj(payload.get("data"))
    repo = _as_obj(data.get("repository"))
    pull = _as_obj(repo.get("pullRequest"))
    thread_nodes = _as_list(_as_obj(pull.get("reviewThreads")).get("nodes"))
    threads: list[CodePrReviewThread] = []
    for raw_node in thread_nodes:
        node = _as_obj(raw_node)
        thread_id = _text(node.get("id"))
        if not thread_id:
            continue
        comment_nodes = _as_list(_as_obj(node.get("comments")).get("nodes"))
        comments: list[CodePrReviewComment] = []
        for raw_item in comment_nodes:
            item = _as_obj(raw_item)
            comment_id = _text(item.get("id"))
            if not comment_id:
                continue
            author = _text(_as_obj(item.get("author")).get("login")) or "ghost"
            body = item.get("body")
            comments.append(
                CodePrReviewComment(
                    id=comment_id,
                    author=author,
                    body=body if isinstance(body, str) else "",
                    created_at=_text(item.get("createdAt")),
                    url=_opt_text(item.get("url")),
                )
            )
        line_val = node.get("line")
        orig_val = node.get("originalLine")
        threads.append(
            CodePrReviewThread(
                id=thread_id,
                path=_text(node.get("path")),
                line=line_val
                if isinstance(line_val, int) and not isinstance(line_val, bool)
                else None,
                original_line=(
                    orig_val
                    if isinstance(orig_val, int) and not isinstance(orig_val, bool)
                    else None
                ),
                is_resolved=bool(node.get("isResolved")),
                is_outdated=bool(node.get("isOutdated")),
                comments=comments,
            )
        )
    return threads


def _fetch_review_threads(
    root: Path, gh: str, pr_url: str, fallback_repo: str | None, number: int
) -> list[CodePrReviewThread]:
    match = _PR_URL_RE.search(pr_url)
    if match:
        owner, name = match.group(1), match.group(2)
    elif fallback_repo and "/" in fallback_repo:
        owner, name = fallback_repo.split("/", 1)
    else:
        return []
    try:
        ran = _run_cmd(
            root,
            [
                gh,
                "api",
                "graphql",
                "-f",
                f"query={_THREADS_QUERY}",
                "-F",
                f"owner={owner}",
                "-F",
                f"name={name}",
                "-F",
                f"number={number}",
            ],
            timeout=PR_TIMEOUT_S,
        )
    except PrOpError:
        return []
    if not ran.ok:
        return []
    try:
        parsed: object = json.loads(ran.stdout)
    except json.JSONDecodeError:
        return []
    return _parse_review_threads(_as_obj(parsed))


def _status_empty(
    kind: Literal["no_pr", "gh_missing", "gh_auth_required", "not_git_repo", "unavailable"],
    *,
    branch: str = "",
    base_branch: str = "main",
    repo: str = "",
    detail: str | None = None,
) -> CodePrStatusResult:
    return CodePrStatusResult(
        status=kind,
        branch=branch,
        default_base_branch=base_branch,
        repo=repo,
        checks=[],
        threads=[],
        detail=detail,
    )


def _status_from_view(ctx: _PrContext, viewed: _Ran, *, include_logs: bool) -> CodePrStatusResult:
    if not viewed.ok:
        err_text = f"{viewed.stderr}\n{viewed.stdout}"
        if _is_auth_error(err_text):
            return _status_empty(
                "gh_auth_required",
                branch=ctx.branch,
                base_branch=ctx.base_branch,
                repo=ctx.repo,
                detail="Run `gh auth login` to connect GitHub CLI.",
            )
        if _is_no_pr_error(err_text):
            return _status_empty(
                "no_pr", branch=ctx.branch, base_branch=ctx.base_branch, repo=ctx.repo
            )
        return _status_empty(
            "unavailable",
            branch=ctx.branch,
            base_branch=ctx.base_branch,
            repo=ctx.repo,
            detail=_failure_line(viewed, "GitHub CLI couldn't read this branch's pull request."),
        )
    try:
        raw_data: object = json.loads(viewed.stdout)
    except json.JSONDecodeError:
        return _status_empty(
            "unavailable",
            branch=ctx.branch,
            base_branch=ctx.base_branch,
            repo=ctx.repo,
            detail="GitHub CLI returned unreadable pull request data.",
        )
    data = _as_obj(raw_data)
    raw_number = data.get("number")
    if not isinstance(raw_number, int) or isinstance(raw_number, bool):
        return _status_empty("no_pr", branch=ctx.branch, base_branch=ctx.base_branch, repo=ctx.repo)
    is_draft = bool(data.get("isDraft"))
    body_raw = data.get("body")
    pr = CodePrInfo(
        number=raw_number,
        title=_text(data.get("title")),
        body=body_raw if isinstance(body_raw, str) else "",
        state=_pr_state(_text(data.get("state")) or "OPEN", is_draft=is_draft),
        is_draft=is_draft,
        url=_text(data.get("url")),
        head_branch=_text(data.get("headRefName")) or ctx.branch,
        base_branch=_text(data.get("baseRefName")) or ctx.base_branch,
        mergeable=_opt_text(data.get("mergeable")),
        review_decision=_opt_text(data.get("reviewDecision")),
    )
    checks = _parse_checks(data.get("statusCheckRollup"))
    if include_logs:
        checks = _attach_failed_logs(ctx.root, ctx.gh, checks)
    threads = _fetch_review_threads(ctx.root, ctx.gh, pr.url, ctx.repo or None, pr.number)
    return CodePrStatusResult(
        status="ok",
        branch=ctx.branch,
        default_base_branch=ctx.base_branch,
        repo=ctx.repo,
        pr=pr,
        checks=checks,
        threads=threads,
    )


def pr_status(workspace: str, *, include_logs: bool = True) -> CodePrStatusResult:
    """Read current branch PR metadata, CI check runs, failing logs, and review threads."""
    root = _resolve_repo_root(workspace)
    if root is None:
        return _status_empty("not_git_repo", detail="This workspace isn't inside a git repository.")
    branch = _current_branch(root)
    base_branch = _default_base_branch(root)
    repo = _origin_repo(root) or ""
    if branch is None:
        return _status_empty(
            "not_git_repo",
            base_branch=base_branch,
            repo=repo,
            detail="Detached HEAD: check out a branch to inspect or open a pull request.",
        )
    gh = _gh_bin()
    if gh is None:
        return _status_empty(
            "gh_missing",
            branch=branch,
            base_branch=base_branch,
            repo=repo,
            detail=(
                "Install GitHub CLI (`gh`) to view pull requests, CI checks, and review threads."
            ),
        )
    viewed = _run_cmd(root, [gh, "pr", "view", "--json", _PR_VIEW_FIELDS], timeout=PR_TIMEOUT_S)
    ctx = _PrContext(root=root, gh=gh, branch=branch, base_branch=base_branch, repo=repo)
    return _status_from_view(ctx, viewed, include_logs=include_logs)


def _push_branch_if_needed(root: Path, branch: str) -> str | None:
    if not _git(root, "remote", "get-url", "origin").ok:
        return None
    has_upstream = _git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").ok
    if not has_upstream:
        pushed = _git(root, "push", "-u", "origin", branch, timeout=PR_NETWORK_TIMEOUT_S)
        return None if pushed.ok else _failure_line(pushed, f"Failed to push {branch}.")
    ahead = _git(root, "rev-list", "--count", "@{u}..HEAD")
    if ahead.ok and ahead.stdout.strip().isdigit() and int(ahead.stdout.strip()) > 0:
        pushed = _git(root, "push", "origin", branch, timeout=PR_NETWORK_TIMEOUT_S)
        return None if pushed.ok else _failure_line(pushed, f"Failed to push {branch}.")
    return None


def pr_create(
    workspace: str,
    *,
    title: str,
    body: str = "",
    base_branch: str | None = None,
    draft: bool = False,
) -> CodePrCreateResult:
    """Push the current branch if needed and create a GitHub pull request."""
    root = _require_repo_root(workspace)
    gh = _require_gh()
    branch = _current_branch(root)
    if branch is None:
        raise PrOpError("Cannot create a pull request from a detached HEAD: check out a branch.")
    clean_title = title.strip()
    if not clean_title:
        raise PrOpError("A pull request needs a title.")
    base = _valid_branch(root, base_branch) if base_branch and base_branch.strip() else None
    push_err = _push_branch_if_needed(root, branch)
    if push_err is not None:
        return CodePrCreateResult(ok=False, branch=branch, summary=push_err)
    argv = [gh, "pr", "create", "--title", clean_title, "--body", body.strip()]
    if base:
        argv.extend(["--base", base])
    if draft:
        argv.append("--draft")
    ran = _run_cmd(root, argv, timeout=PR_NETWORK_TIMEOUT_S)
    if not ran.ok:
        return CodePrCreateResult(
            ok=False,
            branch=branch,
            summary=_failure_line(ran, "GitHub CLI couldn't create the pull request."),
        )
    combined = f"{ran.stdout}\n{ran.stderr}"
    pr_match = _PR_URL_RE.search(combined)
    any_match = _ANY_URL_RE.search(ran.stdout)
    url = pr_match.group(0) if pr_match else (any_match.group(0) if any_match else None)
    number = int(pr_match.group(3)) if pr_match else None
    summary = (
        f"Created pull request #{number}: {url}"
        if number is not None and url
        else (f"Created pull request: {url}" if url else f"Created pull request for {branch}.")
    )
    return CodePrCreateResult(ok=True, number=number, url=url, branch=branch, summary=summary)


def pr_resolve_thread(
    workspace: str, *, thread_id: str, resolved: bool = True
) -> CodePrResolveThreadResult:
    """Resolve or unresolve a PR review thread via GitHub GraphQL."""
    root = _require_repo_root(workspace)
    gh = _require_gh()
    clean_id = thread_id.strip()
    if not clean_id:
        raise PrOpError("A review thread id is required.")
    mutation = _RESOLVE_MUTATION if resolved else _UNRESOLVE_MUTATION
    field_name = "resolveReviewThread" if resolved else "unresolveReviewThread"
    ran = _run_cmd(
        root,
        [gh, "api", "graphql", "-f", f"query={mutation}", "-F", f"threadId={clean_id}"],
        timeout=PR_TIMEOUT_S,
    )
    if not ran.ok:
        return CodePrResolveThreadResult(
            ok=False,
            thread_id=clean_id,
            is_resolved=not resolved,
            summary=_failure_line(ran, "Couldn't update that review thread."),
        )
    is_resolved = resolved
    try:
        parsed: object = json.loads(ran.stdout)
        thread = _as_obj(_as_obj(_as_obj(parsed).get("data")).get(field_name)).get("thread")
        resolved_val = _as_obj(thread).get("isResolved")
        if isinstance(resolved_val, bool):
            is_resolved = resolved_val
    except json.JSONDecodeError:
        pass
    return CodePrResolveThreadResult(
        ok=True,
        thread_id=clean_id,
        is_resolved=is_resolved,
        summary="Resolved review thread." if is_resolved else "Reopened review thread.",
    )


def pr_reply(
    workspace: str, *, thread_id: str, body: str, resolve: bool = False
) -> CodePrReplyResult:
    """Reply to a PR review thread via GitHub GraphQL, optionally resolving it."""
    root = _require_repo_root(workspace)
    gh = _require_gh()
    clean_id = thread_id.strip()
    clean_body = body.strip()
    if not clean_id:
        raise PrOpError("A review thread id is required.")
    if not clean_body:
        raise PrOpError("A reply needs a message.")
    ran = _run_cmd(
        root,
        [
            gh,
            "api",
            "graphql",
            "-f",
            f"query={_REPLY_MUTATION}",
            "-F",
            f"threadId={clean_id}",
            "-F",
            f"body={clean_body}",
        ],
        timeout=PR_TIMEOUT_S,
    )
    if not ran.ok:
        return CodePrReplyResult(
            ok=False,
            thread_id=clean_id,
            is_resolved=False,
            summary=_failure_line(ran, "Couldn't post that review reply."),
        )
    comment_id: str | None = None
    comment_url: str | None = None
    try:
        parsed: object = json.loads(ran.stdout)
        reply_obj = _as_obj(
            _as_obj(_as_obj(parsed).get("data")).get("addPullRequestReviewThreadReply")
        )
        comment = _as_obj(reply_obj.get("comment"))
        comment_id = _opt_text(comment.get("id"))
        comment_url = _opt_text(comment.get("url"))
    except json.JSONDecodeError:
        pass
    is_resolved = False
    if resolve:
        resolved_res = pr_resolve_thread(workspace, thread_id=clean_id, resolved=True)
        is_resolved = resolved_res.is_resolved
    summary = "Posted reply and resolved thread." if is_resolved else "Posted reply."
    return CodePrReplyResult(
        ok=True,
        thread_id=clean_id,
        comment_id=comment_id,
        comment_url=comment_url,
        is_resolved=is_resolved,
        summary=summary,
    )


def pr_merge(
    workspace: str, *, method: CodePrMergeMethod = "squash", delete_branch: bool = False
) -> CodePrMergeResult:
    """Merge the current branch's open pull request using squash, merge, or rebase."""
    root = _require_repo_root(workspace)
    gh = _require_gh()
    if _current_branch(root) is None:
        raise PrOpError("Cannot merge a pull request from a detached HEAD: check out a branch.")
    flag = {"squash": "--squash", "merge": "--merge", "rebase": "--rebase"}[method]
    argv = [gh, "pr", "merge", flag]
    if delete_branch:
        argv.append("--delete-branch")
    ran = _run_cmd(root, argv, timeout=PR_NETWORK_TIMEOUT_S)
    if not ran.ok:
        return CodePrMergeResult(
            ok=False,
            method=method,
            summary=_failure_line(ran, "GitHub CLI couldn't merge the pull request."),
        )
    return CodePrMergeResult(
        ok=True,
        method=method,
        summary=_failure_line(ran, "Merged pull request."),
    )
