"""Tests for Atlas Code git actions: worktree_create, worktree_remove, push, and create_pr."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas.api import code_git_ops
from atlas.api.code_git_ops import GitActionOptions, GitOpError, git_action, git_worktrees
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc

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
    """A repository on `main` wired to a local bare `origin` remote."""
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
    return repo, bare


def test_worktree_create_and_remove_lifecycle(repo_with_remote: tuple[Path, Path]) -> None:
    repo, _ = repo_with_remote

    created = git_action(str(repo), "worktree_create", GitActionOptions(branch="feature/wt-one"))
    assert created.ok is True
    assert created.action == "worktree_create"
    assert created.branch == "feature/wt-one"
    assert created.worktree_path is not None
    expected = (repo.parent / "project-feature-wt-one").resolve()
    assert Path(created.worktree_path) == expected
    assert expected.is_dir()

    listed = git_worktrees(str(repo))
    assert any(Path(w.path).resolve() == expected and not w.is_main for w in listed.worktrees)

    removed = git_action(
        str(repo), "worktree_remove", GitActionOptions(worktree_path=created.worktree_path)
    )
    assert removed.ok is True
    assert removed.action == "worktree_remove"
    assert not expected.exists()


def test_worktree_create_existing_branch_and_explicit_path(
    repo_with_remote: tuple[Path, Path], tmp_path: Path
) -> None:
    repo, _ = repo_with_remote
    _git(repo, "branch", "existing-br")
    dest = tmp_path / "custom-wt"

    created = git_action(
        str(repo),
        "worktree_create",
        GitActionOptions(branch="existing-br", worktree_path=str(dest)),
    )
    assert created.ok is True
    assert created.worktree_path == str(dest.resolve())
    assert _git(dest, "branch", "--show-current") == "existing-br"


def test_worktree_remove_refuses_main_and_unknown_paths(
    repo_with_remote: tuple[Path, Path], tmp_path: Path
) -> None:
    repo, _ = repo_with_remote

    with pytest.raises(GitOpError, match="main worktree"):
        git_action(str(repo), "worktree_remove", GitActionOptions(worktree_path=str(repo)))

    other = tmp_path / "not-a-worktree"
    other.mkdir()
    with pytest.raises(GitOpError, match="attached worktree"):
        git_action(str(repo), "worktree_remove", GitActionOptions(worktree_path=str(other)))


def test_worktree_create_refuses_invalid_branch(repo_with_remote: tuple[Path, Path]) -> None:
    repo, _ = repo_with_remote

    for bad in ("-b", "--force", "bad branch", ""):
        with pytest.raises(GitOpError, match="valid branch name"):
            git_action(str(repo), "worktree_create", GitActionOptions(branch=bad))


def test_push_to_bare_remote_and_refusals(repo_with_remote: tuple[Path, Path]) -> None:
    repo, bare = repo_with_remote
    _git(repo, "checkout", "-q", "-b", "feature/push-test")
    (repo / "new.txt").write_text("hello\n")
    _git(repo, "add", "new.txt")
    _git(repo, "commit", "-q", "-m", "add new")

    pushed = git_action(str(repo), "push")
    assert pushed.ok is True
    assert pushed.action == "push"
    assert pushed.branch == "feature/push-test"
    remote_sha = _git(bare, "rev-parse", "refs/heads/feature/push-test")
    assert remote_sha == _git(repo, "rev-parse", "HEAD")

    with pytest.raises(GitOpError, match="Force-push"):
        git_action(str(repo), "push", GitActionOptions(branch="--force"))

    with pytest.raises(GitOpError, match="Force-push"):
        git_action(str(repo), "push", GitActionOptions(paths=["-f"]))

    head_sha = _git(repo, "rev-parse", "HEAD")
    _git(repo, "checkout", "-q", head_sha)
    with pytest.raises(GitOpError, match="detached HEAD"):
        git_action(str(repo), "push")


def test_create_pr_with_stubbed_gh(
    repo_with_remote: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = repo_with_remote
    _git(repo, "checkout", "-q", "-b", "feature/pr-test")
    (repo / "pr.txt").write_text("pr change\n")
    _git(repo, "add", "pr.txt")
    _git(repo, "commit", "-q", "-m", "pr commit")

    captured: list[list[str]] = []
    real_run = subprocess.run

    def fake_run(argv: list[str], *args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if argv and argv[0] == "/fake/gh":
            captured.append(list(argv))
            return subprocess.CompletedProcess(
                argv, 0, stdout="https://github.com/acme/project/pull/42\n", stderr=""
            )
        return cast(subprocess.CompletedProcess[str], real_run(argv, *args, **kwargs))

    def fake_which(name: str, path: str | None = None) -> str | None:
        _ = path
        return "/fake/gh" if name == "gh" else None

    monkeypatch.setattr(shutil, "which", fake_which)
    monkeypatch.setattr(code_git_ops.subprocess, "run", fake_run)

    result = git_action(
        str(repo),
        "create_pr",
        GitActionOptions(
            title="Add PR support",
            body="Implements create_pr.",
            base_branch="main",
            draft=True,
        ),
    )
    assert result.ok is True
    assert result.action == "create_pr"
    assert result.branch == "feature/pr-test"
    assert result.pr_url == "https://github.com/acme/project/pull/42"
    assert captured == [
        [
            "/fake/gh",
            "pr",
            "create",
            "--title",
            "Add PR support",
            "--body",
            "Implements create_pr.",
            "--base",
            "main",
            "--draft",
        ]
    ]


def test_create_pr_requires_gh_and_title(
    repo_with_remote: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = repo_with_remote

    def no_which(_name: str, path: str | None = None) -> str | None:
        _ = path
        return None

    def gh_which(name: str, path: str | None = None) -> str | None:
        _ = path
        return "/fake/gh" if name == "gh" else None

    monkeypatch.setattr(shutil, "which", no_which)
    with pytest.raises(GitOpError, match="GitHub CLI"):
        git_action(str(repo), "create_pr", GitActionOptions(title="Title"))

    monkeypatch.setattr(shutil, "which", gh_which)
    with pytest.raises(GitOpError, match="title"):
        git_action(str(repo), "create_pr", GitActionOptions(title="   "))


def test_code_git_action_rpc_forwards_new_params_to_remote_device(
    client: TestClient, rpc: Rpc
) -> None:
    class _PrDesktop:
        def __init__(self) -> None:
            self.asked: list[tuple[str, Json]] = []

        def answer(self, frame: Json) -> Json:
            method, params = str(frame["method"]), dict(frame["params"])
            self.asked.append((method, params))
            result: Json = (
                {
                    "ok": True,
                    "action": params["action"],
                    "summary": "Created PR.",
                    "branch": "feature/x",
                    "pr_url": "https://github.com/acme/repo/pull/9",
                }
                if method == "code.git_action"
                else {"root": params.get("workspace", ""), "branch": "main"}
            )
            return {"type": "answer", "id": frame["id"], "result": result}

    desktop = _PrDesktop()
    with mac_on_the_line(client, "mac_commands") as mac, mac.serving(cast(Any, desktop)):
        result = rpc.call(
            "code_git.action",
            {
                "workspace_root": "/Users/dev/repo",
                "device_id": "mac-1",
                "action": "create_pr",
                "title": "Ship it",
                "body": "Ready",
                "base_branch": "main",
                "draft": True,
            },
        )

    assert result["ok"] is True
    assert result["pr_url"] == "https://github.com/acme/repo/pull/9"
    assert desktop.asked == [
        (
            "code.git_action",
            {
                "workspace": "/Users/dev/repo",
                "action": "create_pr",
                "paths": [],
                "message": None,
                "branch": None,
                "worktree_path": None,
                "base_branch": "main",
                "title": "Ship it",
                "body": "Ready",
                "draft": True,
                "patch": None,
            },
        )
    ]
