"""Atlas Code git workspace RPCs (`code_git.*`) on real temporary git repositories: status,
diff, worktrees, explicit actions and the repo picker, by session binding or explicit path."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.store import code_sessions
from atlas.store.db import connect
from tests.api.fake_mac import mac_on_the_line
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
def repo(tmp_path: Path) -> Path:
    """A repository on `main` with one commit of `app.py` and `README.md`."""
    folder = tmp_path / "project"
    folder.mkdir()
    _git(folder, "init", "-q", "-b", "main")
    (folder / "app.py").write_text("one\ntwo\nthree\n")
    (folder / "README.md").write_text("# Project\n")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-q", "-m", "initial")
    return folder.resolve()


def _bound(rpc: Rpc, repo: Path) -> str:
    created = rpc.call("code_session.create", {"workspace_root": str(repo)})
    return str(created["session"]["session_id"])


def _files(status: Json) -> dict[str, Json]:
    return {str(each["path"]): each for each in status["files"]}


def test_status_reports_branch_head_and_each_change_with_line_counts(rpc: Rpc, repo: Path) -> None:
    (repo / "app.py").write_text("one\nTWO\nthree\nfour\n")
    (repo / "staged.txt").write_text("a\nb\n")
    _git(repo, "add", "staged.txt")
    (repo / "new.txt").write_text("x\ny\nz\n")
    session_id = _bound(rpc, repo)

    status = rpc.call("code_git.status", {"session_id": session_id})

    assert status["root"] == str(repo)
    assert status["branch"] == "main"
    assert status["head"] == _git(repo, "rev-parse", "HEAD")
    assert status["dirty"] is True
    files = _files(status)
    assert files["app.py"] == {
        "path": "app.py",
        "status": "M",
        "staged": False,
        "unstaged": True,
        "untracked": False,
        "added": 2,
        "removed": 1,
    }
    assert files["staged.txt"]["staged"] is True
    assert files["staged.txt"]["added"] == 2
    assert files["new.txt"]["untracked"] is True
    assert files["new.txt"]["status"] == "??"
    assert files["new.txt"]["added"] == 3


def test_status_by_explicit_workspace_and_refusals(rpc: Rpc, repo: Path, tmp_path: Path) -> None:
    clean = rpc.call("code_git.status", {"workspace_root": str(repo)})
    assert clean["dirty"] is False
    assert clean["files"] == []

    with pytest.raises(RpcError) as neither:
        rpc.call("code_git.status", {})
    assert neither.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as unbound:
        rpc.call("code_git.status", {"session_id": "not-a-code-session"})
    assert unbound.value.code == RpcErrorCode.INVALID_PARAMS

    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(RpcError) as not_git:
        rpc.call("code_git.status", {"workspace_root": str(plain)})
    assert "git repository" in not_git.value.message


def test_diff_whole_per_file_staged_and_untracked(rpc: Rpc, repo: Path) -> None:
    (repo / "app.py").write_text("one\nTWO\nthree\n")
    (repo / "README.md").write_text("# Project\n\nMore.\n")
    _git(repo, "add", "README.md")
    (repo / "fresh.txt").write_text("hello\n")
    session_id = _bound(rpc, repo)

    whole = rpc.call("code_git.diff", {"session_id": session_id})
    assert "app.py" in str(whole["diff"])
    assert "README.md" not in str(whole["diff"])
    assert (whole["added"], whole["removed"], whole["truncated"]) == (1, 1, False)

    staged = rpc.call("code_git.diff", {"session_id": session_id, "staged": True})
    assert "README.md" in str(staged["diff"])
    assert (staged["added"], staged["removed"]) == (2, 0)

    one = rpc.call("code_git.diff", {"session_id": session_id, "path": "app.py"})
    assert "+TWO" in str(one["diff"])

    untracked = rpc.call("code_git.diff", {"session_id": session_id, "path": "fresh.txt"})
    assert "+hello" in str(untracked["diff"])
    assert untracked["added"] == 1


def test_diff_refuses_a_path_outside_the_workspace(rpc: Rpc, repo: Path) -> None:
    session_id = _bound(rpc, repo)
    for escape in ("../outside.txt", "/etc/passwd"):
        with pytest.raises(RpcError) as refused:
            rpc.call("code_git.diff", {"session_id": session_id, "path": escape})
        assert refused.value.code == RpcErrorCode.INVALID_PARAMS
        assert "escapes" in refused.value.message


def test_diff_is_bounded(rpc: Rpc, repo: Path) -> None:
    (repo / "big.txt").write_text("")
    _git(repo, "add", "big.txt")
    _git(repo, "commit", "-q", "-m", "big")
    (repo / "big.txt").write_text("".join(f"line {n:06d} {'x' * 40}\n" for n in range(6000)))

    bounded = rpc.call("code_git.diff", {"workspace_root": str(repo)})

    assert bounded["truncated"] is True
    assert len(str(bounded["diff"])) == 200_000
    assert bounded["added"] == 6000


def test_worktrees_and_branches(rpc: Rpc, repo: Path, tmp_path: Path) -> None:
    _git(repo, "branch", "feature/a")
    other = tmp_path / "other-tree"
    _git(repo, "worktree", "add", "-q", str(other), "-b", "feature/b")

    listed = rpc.call("code_git.worktrees", {"workspace_root": str(repo)})

    assert [(w["branch"], w["is_main"]) for w in listed["worktrees"]] == [
        ("main", True),
        ("feature/b", False),
    ]
    assert listed["branches"] == ["feature/a", "feature/b", "main"]


def test_stage_unstage_revert_and_commit(rpc: Rpc, repo: Path) -> None:
    (repo / "app.py").write_text("changed\n")
    (repo / "README.md").write_text("# Changed\n")
    session_id = _bound(rpc, repo)

    def act(action: str, **extra: object) -> Json:
        return rpc.call("code_git.action", {"session_id": session_id, "action": action, **extra})

    staged = act("stage", paths=["app.py"])
    assert staged["ok"] is True
    assert _git(repo, "diff", "--cached", "--name-only") == "app.py"

    assert act("unstage", paths=["app.py"])["ok"] is True
    assert _git(repo, "diff", "--cached", "--name-only") == ""

    with pytest.raises(RpcError) as everything:
        act("revert")
    assert "Name the files" in everything.value.message
    assert act("revert", paths=["README.md"])["ok"] is True
    assert (repo / "README.md").read_text() == "# Project\n"

    with pytest.raises(RpcError) as wordless:
        act("commit", message="  ")
    assert "message" in wordless.value.message

    act("stage")
    committed = act("commit", message="Change app")
    assert committed["ok"] is True
    assert committed["commit_sha"] == _git(repo, "rev-parse", "HEAD")
    assert _git(repo, "log", "-1", "--format=%s") == "Change app"

    nothing = act("commit", message="Again")
    assert nothing["ok"] is False
    assert nothing["summary"]


def test_branch_actions_update_the_session_binding(rpc: Rpc, repo: Path) -> None:
    session_id = _bound(rpc, repo)

    created = rpc.call(
        "code_git.action",
        {"session_id": session_id, "action": "create_branch", "branch": "feature/new"},
    )
    assert created["ok"] is True
    assert created["branch"] == "feature/new"
    assert _git(repo, "branch", "--show-current") == "feature/new"
    with connect() as db:
        bound = code_sessions.get(db, session_id)
    assert bound is not None and bound.branch == "feature/new"

    back = rpc.call(
        "code_git.action", {"session_id": session_id, "action": "checkout", "branch": "main"}
    )
    assert back["branch"] == "main"
    assert rpc.call("code_session.get", {"session_id": session_id})["session"]["branch"] == "main"

    for bad in ("-D", "has space", "a..b", "@{-1}", ""):
        with pytest.raises(RpcError) as refused:
            rpc.call(
                "code_git.action", {"session_id": session_id, "action": "checkout", "branch": bad}
            )
        assert "valid branch name" in refused.value.message
    assert _git(repo, "branch", "--show-current") == "main"


class _Desktop:
    """A connected desktop answering `code.git_*` asks; `asked` records each (method, params)."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, Json]] = []

    def answer(self, frame: Json) -> Json:
        method, params = frame["method"], frame["params"]
        self.asked.append((method, params))
        results: dict[str, Json] = {
            "code.git_context": {"root": params.get("workspace", ""), "branch": "main"},
            "code.git_status": {"root": "/Users/dana/app", "branch": "main", "dirty": False},
            "code.git_action": {"ok": True, "action": "checkout", "summary": "ok", "branch": "dev"},
            "coding.projects": {
                "folders": [
                    {
                        "name": "site",
                        "path": "~/code/site",
                        "branch": "main",
                        "origin": {"kind": "github", "repo": "acme/site"},
                    }
                ],
                "cut": False,
                "not_allowed": [],
            },
        }
        return {"type": "answer", "id": frame["id"], "result": results[method]}


def test_a_desktop_workspace_is_asked_over_the_device_line(client: TestClient, rpc: Rpc) -> None:
    desktop = _Desktop()
    with mac_on_the_line(client, "mac_commands") as mac, mac.serving(cast(Any, desktop)):
        created = rpc.call(
            "code_session.create", {"workspace_root": "/Users/dana/app", "device_id": "mac-1"}
        )["session"]
        status = rpc.call("code_git.status", {"session_id": created["session_id"]})
        moved = rpc.call(
            "code_git.action",
            {"session_id": created["session_id"], "action": "checkout", "branch": "dev"},
        )
        found = rpc.call("code_git.repos", {"device_id": "mac-1"})

    assert (created["device_id"], created["branch"], created["repo"]) == ("mac-1", "main", "app")
    assert status["root"] == "/Users/dana/app"
    assert moved["branch"] == "dev"
    assert [method for method, _ in desktop.asked] == [
        "code.git_context",
        "code.git_status",
        "code.git_action",
        "coding.projects",
    ]
    assert desktop.asked[2][1] == {
        "workspace": "/Users/dana/app",
        "action": "checkout",
        "paths": [],
        "message": None,
        "branch": "dev",
        "worktree_path": None,
        "base_branch": None,
        "title": None,
        "body": None,
        "draft": False,
        "patch": None,
    }
    assert (
        rpc.call("code_session.get", {"session_id": created["session_id"]})["session"]["branch"]
        == "dev"
    )
    assert [(each["path"], each["repo"]) for each in found["repos"]] == [
        ("/Users/dana/app", "app"),
        ("~/code/site", "acme/site"),
    ]


def test_repos_lists_recent_workspaces_first_then_scanned_ones(
    rpc: Rpc, repo: Path, tmp_path: Path
) -> None:
    nested = tmp_path / "group" / "nested"
    nested.mkdir(parents=True)
    _git(nested, "init", "-q", "-b", "trunk")
    _git(nested, "remote", "add", "origin", "git@github.com:acme/widgets.git")
    (tmp_path / "group" / "not-a-repo").mkdir()
    _bound(rpc, repo)

    found = rpc.call("code_git.repos", {"root": str(tmp_path)})

    repos = found["repos"]
    assert [each["path"] for each in repos] == [str(repo), str(nested.resolve())]
    assert repos[0]["last_used_at"] is not None
    assert repos[1] == {
        "name": "nested",
        "path": str(nested.resolve()),
        "branch": "trunk",
        "repo": "acme/widgets",
        "device_id": None,
        "last_used_at": None,
    }


def test_files_lists_workspace_files_and_filters_by_pattern(rpc: Rpc, repo: Path) -> None:
    (repo / "src").mkdir()
    (repo / "src" / "util.py").write_text("x = 1\n")
    session_id = _bound(rpc, repo)

    all_files = rpc.call("code_git.files", {"session_id": session_id})
    assert set(all_files["files"]) == {"app.py", "README.md", "src/util.py"}
    assert all_files["truncated"] is False

    py_only = rpc.call("code_git.files", {"session_id": session_id, "pattern": "*.py"})
    assert set(py_only["files"]) == {"app.py", "src/util.py"}
    assert py_only["truncated"] is False

    capped = rpc.call("code_git.files", {"session_id": session_id, "limit": 1})
    assert len(capped["files"]) == 1
    assert capped["truncated"] is True

    with pytest.raises(RpcError) as unbound:
        rpc.call("code_git.files", {"session_id": "no-such-session"})
    assert unbound.value.code == RpcErrorCode.SESSION_NOT_FOUND
