"""CI's move of a cloud session's picture upload: an `evidence-upload/<name>` branch holding only a
run's pictures and videos goes to `refs/evidence/<name>` at the same commit and the branch is
deleted; anything else is left as it is, with the reason in the log."""

import json
import os
import subprocess
from pathlib import Path

import move_evidence_uploads
import pytest
from move_evidence_uploads import move_uploads

from tests.waits import HANG_GUARD

RUN = "2026-11-19-10-00-00-4242"
NAME = f"{RUN}-a1b2c3"
UPLOAD_REF = f"refs/heads/evidence-upload/{NAME}"
UPLOADER = {
    "GIT_AUTHOR_NAME": "verify-atlas",
    "GIT_AUTHOR_EMAIL": "verify-atlas@users.noreply.github.com",
    "GIT_COMMITTER_NAME": "verify-atlas",
    "GIT_COMMITTER_EMAIL": "verify-atlas@users.noreply.github.com",
}


def git(where: Path, *args: str, env: dict[str, str] | None = None) -> str:
    return subprocess.run(
        ["git", "-C", str(where), *args],
        capture_output=True,
        text=True,
        check=True,
        env={**os.environ, **(env or {})},
    ).stdout.strip()


@pytest.fixture
def remote(tmp_path: Path) -> Path:
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
    return bare


@pytest.fixture
def checkout(tmp_path: Path, remote: Path) -> Path:
    repo = tmp_path / "checkout"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    git(repo, "remote", "add", "origin", str(remote))
    return repo


def upload(remote: Path, files: dict[str, bytes], *, name: str = NAME, parent: str = "") -> str:
    """An upload as a session pushes one: a commit of `files` on `evidence-upload/<name>`."""
    index = remote / f"index-{name}"
    env = {**UPLOADER, "GIT_INDEX_FILE": str(index)}
    for place, content in files.items():
        blob = (
            subprocess.run(
                ["git", "-C", str(remote), "hash-object", "-w", "--stdin"],
                input=content,
                capture_output=True,
                check=True,
            )
            .stdout.decode()
            .strip()
        )
        git(remote, "update-index", "--add", "--cacheinfo", f"100644,{blob},{place}", env=env)
    tree = git(remote, "write-tree", env=env)
    index.unlink()
    parents = ["-p", parent] if parent else []
    commit = git(remote, "commit-tree", "--no-gpg-sign", *parents, "-m", "evidence", tree, env=env)
    git(remote, "update-ref", f"refs/heads/evidence-upload/{name}", commit)
    return commit


def refs(remote: Path) -> dict[str, str]:
    listed = git(remote, "for-each-ref", "--format=%(refname) %(objectname)")
    return {ref: commit for ref, commit in (line.split() for line in listed.splitlines())}


PICTURES = {f"{RUN}/home/before.png": b"\x89PNG before", f"{RUN}/flow.mp4": b"clip"}


def test_a_runs_pictures_move_under_refs_evidence_at_the_same_commit(
    remote: Path, checkout: Path
) -> None:
    commit = upload(remote, PICTURES)

    assert move_uploads("origin", repo=checkout) == 0

    assert refs(remote) == {f"refs/evidence/{NAME}": commit}


@pytest.mark.parametrize(
    ("files", "why"),
    [
        ({f"{RUN}/home/a.png": b"png", f"{RUN}/keys.txt": b"secret"}, "isn't a picture or video"),
        ({"mine/home/a.png": b"png"}, "isn't a picture or video under a run id"),
        ({"a.png": b"png"}, "isn't a picture or video under a run id"),
    ],
    ids=["not-a-picture", "not-a-run-id", "no-run-folder"],
)
def test_an_upload_holding_anything_else_is_left_as_it_is(
    remote: Path,
    checkout: Path,
    capsys: pytest.CaptureFixture[str],
    files: dict[str, bytes],
    why: str,
) -> None:
    commit = upload(remote, files)

    assert move_uploads("origin", repo=checkout) == 0

    assert refs(remote) == {UPLOAD_REF: commit}
    assert why in capsys.readouterr().out


def test_an_upload_with_a_parent_is_left_as_it_is(
    remote: Path, checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    base = upload(remote, PICTURES, name=f"{RUN}-000000")
    git(remote, "update-ref", "-d", f"refs/heads/evidence-upload/{RUN}-000000")
    git(remote, "update-ref", "refs/heads/main", base)
    commit = upload(remote, {f"{RUN}/home/after.png": b"png"}, parent=base)

    assert move_uploads("origin", repo=checkout) == 0

    assert refs(remote) == {"refs/heads/main": base, UPLOAD_REF: commit}
    assert "has a parent" in capsys.readouterr().out


def test_an_upload_over_publishs_size_limit_is_left_as_it_is(
    remote: Path,
    checkout: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(move_evidence_uploads, "MAX_BYTES", 4)
    commit = upload(remote, {f"{RUN}/home/a.png": b"12345"})

    assert move_uploads("origin", repo=checkout) == 0

    assert refs(remote) == {UPLOAD_REF: commit}
    assert "over publish's limit" in capsys.readouterr().out


def test_on_a_pull_request_only_the_uploads_its_description_links_move(
    remote: Path, checkout: Path
) -> None:
    linked = upload(remote, PICTURES)
    other = upload(remote, PICTURES | {f"{RUN}/b.png": b"b"}, name=f"{RUN}-ffffff")
    body = f"## Before and after\n![a](https://github.com/o/r/raw/{linked}/{RUN}/home/before.png)"

    assert move_uploads("origin", repo=checkout, linked_by=body) == 0

    assert refs(remote) == {
        f"refs/evidence/{NAME}": linked,
        f"refs/heads/evidence-upload/{RUN}-ffffff": other,
    }


def test_the_mover_takes_exactly_the_kinds_and_size_publish_uploads() -> None:
    root = Path(__file__).resolve().parents[2]
    publish = (root / ".claude/skills/verify-atlas/publish.mjs").as_uri()
    shown = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            f"import * as p from {publish!r}; "
            "console.log(JSON.stringify([[...p.PICTURES, ...p.VIDEOS].sort(), p.MAX_BYTES]))",
        ],
        capture_output=True,
        text=True,
        check=True,
        timeout=HANG_GUARD,
    ).stdout.strip()

    kinds, limit = json.loads(shown)
    assert (set(kinds), limit) == (move_evidence_uploads.KINDS, move_evidence_uploads.MAX_BYTES)


def test_an_upload_another_mover_moved_first_counts_as_moved(
    tmp_path: Path,
    remote: Path,
    checkout: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commit = upload(remote, PICTURES)
    second = tmp_path / "second"
    subprocess.run(["git", "init", "-q", str(second)], check=True)
    git(second, "remote", "add", "origin", str(remote))
    listed = move_evidence_uploads.uploads("origin", second)
    assert move_uploads("origin", repo=checkout) == 0

    def as_listed_before(remote: str, repo: Path) -> dict[str, str]:
        return listed

    monkeypatch.setattr(move_evidence_uploads, "uploads", as_listed_before)

    assert move_uploads("origin", repo=second) == 0

    assert refs(remote) == {f"refs/evidence/{NAME}": commit}
    assert "was already moved" in capsys.readouterr().out


def test_an_upload_not_named_as_publish_names_one_is_left_as_it_is(
    remote: Path, checkout: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    commit = upload(remote, PICTURES, name="main")

    assert move_uploads("origin", repo=checkout) == 0

    assert refs(remote) == {"refs/heads/evidence-upload/main": commit}
    assert "its name isn't" in capsys.readouterr().out
