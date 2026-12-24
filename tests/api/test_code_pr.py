"""Tests for Atlas Code PR & CI operations (`code_pr_ops`) and WebSocket RPCs (`code_pr.*`)."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from atlas.api import code_pr_ops
from atlas.api.code_pr_ops import (
    PrOpError,
    pr_create,
    pr_merge,
    pr_reply,
    pr_resolve_thread,
    pr_status,
)
from atlas.api.contracts.rpc import RpcErrorCode
from tests.api.rpc import Rpc, RpcError

type Json = dict[str, Any]


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True, shell=False
    )
    return done.stdout.strip()


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{name}_NAME", "Atlas Test")
        monkeypatch.setenv(f"GIT_{name}_EMAIL", "atlas@example.com")


@pytest.fixture
def repo_with_remote(tmp_path: Path) -> tuple[Path, Path]:
    """A repository on `feat/pr-panel` wired to a local bare `origin` remote."""
    bare = (tmp_path / "origin.git").resolve()
    bare.mkdir()
    _git(bare, "init", "-q", "--bare")

    repo = (tmp_path / "project").resolve()
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "app.py").write_text("print('hi')\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "initial")
    _git(repo, "remote", "add", "origin", str(bare))
    _git(repo, "push", "-q", "-u", "origin", "main")
    _git(repo, "checkout", "-q", "-b", "feat/pr-panel")
    (repo / "pr.py").write_text("x = 1\n")
    _git(repo, "add", "pr.py")
    _git(repo, "commit", "-q", "-m", "add pr module")
    return repo, bare


def _stub_gh(
    monkeypatch: pytest.MonkeyPatch,
    responder: Callable[[list[str]], tuple[int, str, str]],
) -> list[list[str]]:
    captured: list[list[str]] = []
    real_run = subprocess.run

    def fake_which(name: str, path: str | None = None) -> str | None:
        _ = path
        return "/fake/gh" if name == "gh" else None

    def fake_run(argv: list[str], *args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if argv and argv[0] == "/fake/gh":
            captured.append(list(argv))
            code, stdout, stderr = responder(list(argv))
            return subprocess.CompletedProcess(argv, code, stdout=stdout, stderr=stderr)
        return cast(subprocess.CompletedProcess[str], real_run(argv, *args, **kwargs))

    monkeypatch.setattr(shutil, "which", fake_which)
    monkeypatch.setattr(code_pr_ops.subprocess, "run", fake_run)
    return captured


def _sample_pr_view() -> Json:
    return {
        "number": 88,
        "title": "Add PR & CI finish-line panel",
        "body": "Ships the PR panel.",
        "state": "OPEN",
        "isDraft": False,
        "url": "https://github.com/acme/project/pull/88",
        "headRefName": "feat/pr-panel",
        "baseRefName": "main",
        "mergeable": "MERGEABLE",
        "reviewDecision": "CHANGES_REQUESTED",
        "statusCheckRollup": [
            {
                "__typename": "CheckRun",
                "name": "pytest",
                "status": "COMPLETED",
                "conclusion": "FAILURE",
                "workflowName": "CI",
                "detailsUrl": "https://github.com/acme/project/actions/runs/1234567/job/99",
            },
            {
                "__typename": "CheckRun",
                "name": "typecheck",
                "status": "COMPLETED",
                "conclusion": "SUCCESS",
                "workflowName": "CI",
                "detailsUrl": "https://github.com/acme/project/actions/runs/1234567/job/100",
            },
            {
                "__typename": "StatusContext",
                "context": "vercel/preview",
                "state": "PENDING",
                "targetUrl": "https://vercel.example/deploy/1",
            },
        ],
    }


def _sample_threads_payload() -> Json:
    return {
        "data": {
            "repository": {
                "pullRequest": {
                    "reviewThreads": {
                        "nodes": [
                            {
                                "id": "PRRT_kwDO123",
                                "path": "atlas/api/code_pr_ops.py",
                                "line": 42,
                                "originalLine": 40,
                                "isResolved": False,
                                "isOutdated": False,
                                "comments": {
                                    "nodes": [
                                        {
                                            "id": "PRRC_1",
                                            "body": "Please bound log size.",
                                            "createdAt": "2026-12-23T12:00:00Z",
                                            "url": "https://github.com/acme/project/pull/88#discussion_r1",
                                            "author": {"login": "octocat"},
                                        }
                                    ]
                                },
                            }
                        ]
                    }
                }
            }
        }
    }


def test_pr_status_reads_metadata_checks_failed_logs_and_threads(
    repo_with_remote: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = repo_with_remote

    def responder(argv: list[str]) -> tuple[int, str, str]:
        if argv[1:3] == ["pr", "view"]:
            return 0, json.dumps(_sample_pr_view()), ""
        if argv[1:6] == ["run", "view", "--job", "99", "--log-failed"]:
            return 0, "\x1b[31mAssertionError: expected 200, got 500\x1b[0m\n", ""
        if argv[1:3] == ["api", "graphql"]:
            return 0, json.dumps(_sample_threads_payload()), ""
        raise AssertionError(f"unexpected gh argv: {argv}")

    captured = _stub_gh(monkeypatch, responder)
    result = pr_status(str(repo))

    assert result.status == "ok"
    assert result.branch == "feat/pr-panel"
    assert result.pr is not None
    assert result.pr.number == 88
    assert result.pr.state == "open"
    assert result.pr.mergeable == "MERGEABLE"
    assert result.pr.review_decision == "CHANGES_REQUESTED"
    assert len(result.checks) == 3
    assert result.checks[0].name == "pytest"
    assert result.checks[0].state == "fail"
    assert result.checks[0].conclusion == "FAILURE"
    assert result.checks[0].failed_log == "AssertionError: expected 200, got 500"
    assert result.checks[1].state == "pass"
    assert result.checks[1].failed_log is None
    assert result.checks[2].name == "vercel/preview"
    assert result.checks[2].state == "pending"
    assert len(result.threads) == 1
    assert result.threads[0].id == "PRRT_kwDO123"
    assert result.threads[0].path == "atlas/api/code_pr_ops.py"
    assert result.threads[0].line == 42
    assert result.threads[0].is_resolved is False
    assert result.threads[0].comments[0].author == "octocat"
    assert any(cmd[1:6] == ["run", "view", "--job", "99", "--log-failed"] for cmd in captured)


def test_pr_status_survives_failed_log_and_thread_timeouts(
    repo_with_remote: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = repo_with_remote

    def responder(argv: list[str]) -> tuple[int, str, str]:
        if argv[1:3] == ["pr", "view"]:
            return 0, json.dumps(_sample_pr_view()), ""
        raise subprocess.TimeoutExpired(argv, 15.0)

    _stub_gh(monkeypatch, responder)
    result = pr_status(str(repo))
    assert result.status == "ok"
    assert result.pr is not None and result.pr.number == 88
    assert len(result.checks) == 3
    assert result.checks[0].failed_log is None
    assert result.threads == []


def test_pr_status_degrades_gracefully_across_missing_gh_auth_no_pr_and_non_repo(
    repo_with_remote: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = repo_with_remote
    plain_dir = tmp_path / "plain"
    plain_dir.mkdir()
    assert pr_status(str(plain_dir)).status == "not_git_repo"

    def no_which(_name: str, path: str | None = None) -> str | None:
        _ = path
        return None

    def unauth_responder(_argv: list[str]) -> tuple[int, str, str]:
        return 1, "", "To get started with GitHub CLI, please run: gh auth login"

    def no_pr_responder(_argv: list[str]) -> tuple[int, str, str]:
        return 1, "", 'no pull requests found for branch "feat/pr-panel"'

    monkeypatch.setattr(shutil, "which", no_which)
    missing = pr_status(str(repo))
    assert missing.status == "gh_missing"
    assert missing.branch == "feat/pr-panel"

    _stub_gh(monkeypatch, unauth_responder)
    unauth = pr_status(str(repo))
    assert unauth.status == "gh_auth_required"

    _stub_gh(monkeypatch, no_pr_responder)
    no_pr = pr_status(str(repo))
    assert no_pr.status == "no_pr"
    assert no_pr.branch == "feat/pr-panel"
    assert no_pr.default_base_branch == "main"


def test_pr_create_pushes_branch_and_returns_number_and_url(
    repo_with_remote: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, bare = repo_with_remote

    def responder(argv: list[str]) -> tuple[int, str, str]:
        assert argv[1:3] == ["pr", "create"]
        return 0, "https://github.com/acme/project/pull/101\n", ""

    captured = _stub_gh(monkeypatch, responder)
    created = pr_create(
        str(repo),
        title="Ship PR panel",
        body="Includes CI checks and threads.",
        base_branch="main",
        draft=True,
    )

    assert created.ok is True
    assert created.number == 101
    assert created.url == "https://github.com/acme/project/pull/101"
    assert created.branch == "feat/pr-panel"
    assert _git(bare, "rev-parse", "refs/heads/feat/pr-panel") == _git(repo, "rev-parse", "HEAD")
    assert captured == [
        [
            "/fake/gh",
            "pr",
            "create",
            "--title",
            "Ship PR panel",
            "--body",
            "Includes CI checks and threads.",
            "--base",
            "main",
            "--draft",
        ]
    ]

    with pytest.raises(PrOpError, match="title"):
        pr_create(str(repo), title="   ")


def test_pr_reply_resolve_and_merge_call_expected_gh_commands(
    repo_with_remote: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = repo_with_remote

    def responder(argv: list[str]) -> tuple[int, str, str]:
        if argv[1:3] == ["api", "graphql"]:
            query_arg = next((a for a in argv if "mutation(" in a), "")
            if "addPullRequestReviewThreadReply" in query_arg:
                return (
                    0,
                    json.dumps(
                        {
                            "data": {
                                "addPullRequestReviewThreadReply": {
                                    "comment": {
                                        "id": "PRRC_9",
                                        "url": "https://github.com/acme/project/pull/88#discussion_r9",
                                    }
                                }
                            }
                        }
                    ),
                    "",
                )
            if "resolveReviewThread" in query_arg:
                return (
                    0,
                    json.dumps(
                        {
                            "data": {
                                "resolveReviewThread": {
                                    "thread": {"id": "PRRT_1", "isResolved": True}
                                }
                            }
                        }
                    ),
                    "",
                )
            if "unresolveReviewThread" in query_arg:
                return (
                    0,
                    json.dumps(
                        {
                            "data": {
                                "unresolveReviewThread": {
                                    "thread": {"id": "PRRT_1", "isResolved": False}
                                }
                            }
                        }
                    ),
                    "",
                )
        if argv[1:3] == ["pr", "merge"]:
            return 0, "Merged pull request #88\n", ""
        raise AssertionError(f"unexpected gh argv: {argv}")

    captured = _stub_gh(monkeypatch, responder)

    replied = pr_reply(str(repo), thread_id="PRRT_1", body="Fixed in latest commit.", resolve=True)
    assert replied.ok is True
    assert replied.comment_id == "PRRC_9"
    assert replied.is_resolved is True

    unresolved = pr_resolve_thread(str(repo), thread_id="PRRT_1", resolved=False)
    assert unresolved.ok is True
    assert unresolved.is_resolved is False

    merged = pr_merge(str(repo), method="squash", delete_branch=True)
    assert merged.ok is True
    assert merged.method == "squash"
    assert any(
        cmd == ["/fake/gh", "pr", "merge", "--squash", "--delete-branch"] for cmd in captured
    )


def test_code_pr_rpcs_via_ws(
    rpc: Rpc, repo_with_remote: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = repo_with_remote
    created_session = rpc.call("code_session.create", {"workspace_root": str(repo)})
    session_id = str(created_session["session"]["session_id"])

    def responder(argv: list[str]) -> tuple[int, str, str]:
        if argv[1:3] == ["pr", "view"]:
            return 1, "", "no pull requests found for branch"
        if argv[1:3] == ["pr", "create"]:
            return 0, "https://github.com/acme/project/pull/55\n", ""
        if argv[1:3] == ["pr", "merge"]:
            return 0, "Merged\n", ""
        if argv[1:3] == ["api", "graphql"]:
            return (
                0,
                json.dumps(
                    {
                        "data": {
                            "addPullRequestReviewThreadReply": {
                                "comment": {
                                    "id": "PRRC_2",
                                    "url": "https://github.com/x/y/pull/55#r2",
                                }
                            },
                            "resolveReviewThread": {"thread": {"id": "PRRT_2", "isResolved": True}},
                        }
                    }
                ),
                "",
            )
        raise AssertionError(f"unexpected gh argv: {argv}")

    _stub_gh(monkeypatch, responder)

    status = rpc.call("code_pr.status", {"session_id": session_id})
    assert status["status"] == "no_pr"
    assert status["branch"] == "feat/pr-panel"

    pr_res = rpc.call(
        "code_pr.create",
        {"session_id": session_id, "title": "RPC PR", "body": "Body", "draft": False},
    )
    assert pr_res["ok"] is True
    assert pr_res["number"] == 55

    reply_res = rpc.call(
        "code_pr.reply",
        {"session_id": session_id, "thread_id": "PRRT_2", "body": "Done", "resolve": False},
    )
    assert reply_res["ok"] is True
    assert reply_res["comment_id"] == "PRRC_2"

    resolve_res = rpc.call(
        "code_pr.resolve_thread",
        {"session_id": session_id, "thread_id": "PRRT_2", "resolved": True},
    )
    assert resolve_res["ok"] is True
    assert resolve_res["is_resolved"] is True

    merge_res = rpc.call("code_pr.merge", {"session_id": session_id, "method": "rebase"})
    assert merge_res["ok"] is True
    assert merge_res["method"] == "rebase"

    remote_status = rpc.call(
        "code_pr.status", {"workspace_root": "/Users/dev/repo", "device_id": "mac-remote"}
    )
    assert remote_status["status"] == "unavailable"

    with pytest.raises(RpcError) as exc:
        rpc.call("code_pr.status", {"session_id": "missing-session"})
    assert exc.value.code == RpcErrorCode.INVALID_PARAMS
