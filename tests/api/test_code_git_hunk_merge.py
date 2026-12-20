"""Backend tests for safe hunk revert (`revert_hunk`) and worktree merge (`merge_worktree`)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from atlas.api import code_git_ops
from atlas.api.code_git_ops import GitActionOptions, GitOpError
from atlas.api.contracts.rpc import RpcErrorCode
from tests.api.rpc import Rpc, RpcError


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
    folder = tmp_path / "project"
    folder.mkdir()
    _git(folder, "init", "-q", "-b", "main")
    lines = [f"line-{i}" for i in range(1, 21)]
    (folder / "app.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "notes.md").write_text("-- intro\nbody\n", encoding="utf-8")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-q", "-m", "initial")
    return folder.resolve()


def _extract_hunks(diff_text: str) -> list[str]:
    lines = diff_text.splitlines()
    headers: list[str] = []
    hunks: list[list[str]] = []
    current: list[str] | None = None
    for line in lines:
        if line.startswith("@@ "):
            if current is not None:
                hunks.append(current)
            current = [line]
        elif current is not None:
            current.append(line)
        elif line.startswith(("--- ", "+++ ")):
            headers.append(line)
    if current is not None:
        hunks.append(current)
    return ["\n".join([*headers, *hunk]) + "\n" for hunk in hunks]


def test_revert_hunk_reverts_one_hunk_and_keeps_another(rpc: Rpc, repo: Path) -> None:
    original = (repo / "app.py").read_text(encoding="utf-8").splitlines()
    modified = list(original)
    modified[1] = "LINE-2-CHANGED"
    modified[18] = "LINE-19-CHANGED"
    (repo / "app.py").write_text("\n".join(modified) + "\n", encoding="utf-8")

    session_id = str(
        rpc.call("code_session.create", {"workspace_root": str(repo)})["session"]["session_id"]
    )
    diff = rpc.call("code_git.diff", {"session_id": session_id, "path": "app.py"})
    hunks = _extract_hunks(str(diff["diff"]))
    assert len(hunks) == 2

    reverted = rpc.call(
        "code_git.action",
        {"session_id": session_id, "action": "revert_hunk", "patch": hunks[0]},
    )
    assert reverted["ok"] is True
    assert reverted["action"] == "revert_hunk"
    assert "app.py" in str(reverted["summary"])

    after = (repo / "app.py").read_text(encoding="utf-8").splitlines()
    assert after[1] == "line-2"
    assert after[18] == "LINE-19-CHANGED"


def test_revert_hunk_handles_markdown_dashes_in_hunk_body(repo: Path) -> None:
    (repo / "notes.md").write_text("replaced\nbody\n", encoding="utf-8")
    diff = code_git_ops.git_diff(str(repo), path="notes.md").diff
    hunks = _extract_hunks(diff)
    assert len(hunks) == 1
    assert "--- intro" in hunks[0]

    result = code_git_ops.git_action(str(repo), "revert_hunk", GitActionOptions(patch=hunks[0]))
    assert result.ok is True
    assert (repo / "notes.md").read_text(encoding="utf-8") == "-- intro\nbody\n"


@pytest.mark.parametrize(
    "bad_patch",
    [
        "",
        "not a diff at all\n",
        "--- a/../outside.txt\n+++ b/../outside.txt\n@@ -1 +1 @@\n-a\n+b\n",
        "--- a/sub/../../outside.txt\n+++ b/app.py\n@@ -1 +1 @@\n-a\n+b\n",
        "--- /etc/passwd\n+++ b/app.py\n@@ -1 +1 @@\n-a\n+b\n",
        "--- a//etc/passwd\n+++ b/app.py\n@@ -1 +1 @@\n-a\n+b\n",
        "--- a/app.py\n+++ b/app.py\n",
    ],
)
def test_revert_hunk_rejects_invalid_and_traversal_patches(repo: Path, bad_patch: str) -> None:
    with pytest.raises(GitOpError):
        code_git_ops.git_action(str(repo), "revert_hunk", GitActionOptions(patch=bad_patch))


def test_revert_hunk_errors_clearly_when_hunk_no_longer_applies(rpc: Rpc, repo: Path) -> None:
    stale_patch = (
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -1,3 +1,3 @@\n"
        " line-1\n"
        "-line-2\n"
        "+DOES-NOT-EXIST-IN-WORKTREE\n"
        " line-3\n"
    )
    with pytest.raises(RpcError) as err:
        rpc.call(
            "code_git.action",
            {"workspace_root": str(repo), "action": "revert_hunk", "patch": stale_patch},
        )
    assert err.value.code == RpcErrorCode.INVALID_PARAMS
    assert "revert hunk" in err.value.message.lower()


def test_merge_worktree_cleanly_merges_secondary_branch_into_main(
    rpc: Rpc, repo: Path, tmp_path: Path
) -> None:
    wt = tmp_path / "wt-feat"
    _git(repo, "worktree", "add", "-q", "-b", "feat/parallel", str(wt))
    (wt / "feature.py").write_text("value = 42\n", encoding="utf-8")
    _git(wt, "add", "feature.py")
    _git(wt, "commit", "-q", "-m", "Add feature")

    result = rpc.call(
        "code_git.action",
        {"workspace_root": str(wt), "action": "merge_worktree", "branch": "feat/parallel"},
    )
    assert result["ok"] is True
    assert result["action"] == "merge_worktree"
    assert result["branch"] == "feat/parallel"
    assert result["commit_sha"] == _git(repo, "rev-parse", "HEAD")
    assert (repo / "feature.py").read_text(encoding="utf-8") == "value = 42\n"
    assert _git(repo, "status", "--porcelain") == ""


def test_merge_worktree_derives_branch_from_worktree_path(repo: Path, tmp_path: Path) -> None:
    wt = tmp_path / "wt-derived"
    _git(repo, "worktree", "add", "-q", "-b", "feat/derived", str(wt))
    (wt / "derived.txt").write_text("ok\n", encoding="utf-8")
    _git(wt, "add", "derived.txt")
    _git(wt, "commit", "-q", "-m", "Add derived")

    res = code_git_ops.git_action(
        str(repo), "merge_worktree", GitActionOptions(worktree_path=str(wt))
    )
    assert res.ok is True
    assert res.branch == "feat/derived"
    assert (repo / "derived.txt").read_text(encoding="utf-8") == "ok\n"


def test_merge_worktree_refuses_dirty_worktree_and_merging_main_into_itself(
    repo: Path, tmp_path: Path
) -> None:
    wt = tmp_path / "wt-dirty"
    _git(repo, "worktree", "add", "-q", "-b", "feat/dirty", str(wt))
    (wt / "uncommitted.txt").write_text("wip\n", encoding="utf-8")

    with pytest.raises(GitOpError, match="uncommitted changes"):
        code_git_ops.git_action(str(wt), "merge_worktree", GitActionOptions(branch="feat/dirty"))

    with pytest.raises(GitOpError, match="into itself"):
        code_git_ops.git_action(str(repo), "merge_worktree", GitActionOptions(branch="main"))

    with pytest.raises(GitOpError, match="into itself"):
        code_git_ops.git_action(
            str(repo), "merge_worktree", GitActionOptions(worktree_path=str(repo))
        )


def test_merge_worktree_aborts_cleanly_on_conflict_without_leaving_markers(
    rpc: Rpc, repo: Path, tmp_path: Path
) -> None:
    wt = tmp_path / "wt-conflict"
    _git(repo, "worktree", "add", "-q", "-b", "feat/conflict", str(wt))

    (repo / "app.py").write_text("main-side-edit\n", encoding="utf-8")
    _git(repo, "add", "app.py")
    _git(repo, "commit", "-q", "-m", "Main edit")

    (wt / "app.py").write_text("feature-side-edit\n", encoding="utf-8")
    _git(wt, "add", "app.py")
    _git(wt, "commit", "-q", "-m", "Feature edit")

    with pytest.raises(RpcError) as err:
        rpc.call(
            "code_git.action",
            {"workspace_root": str(wt), "action": "merge_worktree", "branch": "feat/conflict"},
        )
    assert err.value.code == RpcErrorCode.INVALID_PARAMS
    assert "app.py" in err.value.message
    assert "conflict" in err.value.message.lower()

    assert _git(repo, "status", "--porcelain") == ""
    assert (repo / "app.py").read_text(encoding="utf-8") == "main-side-edit\n"
    merge_head = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "MERGE_HEAD"],
        cwd=repo,
        capture_output=True,
        shell=False,
        check=False,
    )
    assert merge_head.returncode != 0
