"""verify-atlas publish from where GitHub's API is refused (a Claude Code cloud session): the same
parentless commit, built with git alone beside the user's index, pushed to a branch of its own
under `evidence-upload/`, and the same markdown lines for it
(docs/adr/2026-11-19-a-cloud-session-uploads-pr-pictures-through-a-transient-branch.md)."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from tests.waits import HANG_GUARD

ROOT = Path(__file__).resolve().parents[2]
PUBLISH = (ROOT / ".claude/skills/verify-atlas/publish.mjs").as_uri()
RUN = "2026-11-19-10-00-00-4242"
UPLOAD = re.compile(rf"refs/heads/evidence-upload/{RUN}-[0-9a-f]{{6}}")


def git(where: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(where), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """A checkout whose origin is GitHub's o/r by name, and a bare repo here by its push URL."""
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    git(repo, "remote", "add", "origin", "https://github.com/o/r.git")
    git(repo, "config", "remote.origin.pushurl", str(remote))
    (repo / "notes.txt").write_text("the user's own work, staged\n")
    git(repo, "add", "notes.txt")
    return repo


def publish(repo: Path, files: list[str], *, upload: bool) -> subprocess.CompletedProcess[str]:
    # A PATH holding node and git alone: no `gh`, so GitHub's API is out of reach, as in a cloud
    # session; no HOME, so no one's git config or identity leaks in.
    with tempfile.TemporaryDirectory() as only:
        for tool in ("node", "git"):
            found = shutil.which(tool)
            assert found, f"the verify-atlas tests need {tool}"
            (Path(only) / tool).symlink_to(found)
        asked = {"fail": "fail", "root": str(repo), "upload": upload}
        script = f"""
import {{ publish }} from {PUBLISH!r};
const fail = (message) => {{ throw new Error(message); }};
const lines = publish({json.dumps(files)}, {{ ...{json.dumps(asked)}, fail }});
console.log(JSON.stringify(lines));
"""
        return subprocess.run(
            ["node", "--input-type=module", "-e", script],
            capture_output=True,
            text=True,
            timeout=HANG_GUARD,
            cwd=repo,
            env={"PATH": only},
        )


def evidence(repo: Path, path: str, content: bytes) -> str:
    file = repo / ".verify" / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    return str(file)


def uploads(repo: Path) -> dict[str, str]:
    remote = Path(git(repo, "config", "remote.origin.pushurl"))
    listed = git(remote, "for-each-ref", "--format=%(refname) %(objectname)")
    return {ref: commit for ref, commit in (line.split() for line in listed.splitlines())}


@pytest.mark.parametrize("upload", [True, False], ids=["asked", "api-refused"])
def test_an_upload_pushes_publishs_commit_to_its_own_branch_and_prints_publishs_lines(
    checkout: Path, upload: bool
) -> None:
    files = {
        f"{RUN}/evidence/home/before.png": b"\x89PNG before",
        f"{RUN}/evidence/home/after.png": b"\x89PNG after",
        f"linux/{RUN}/evidence/flow.mp4": b"mp4 clip",
    }
    paths = [evidence(checkout, path, content) for path, content in files.items()]
    status = git(checkout, "status", "--porcelain")
    staged = git(checkout, "ls-files", "--stage")

    done = publish(checkout, paths, upload=upload)

    assert done.returncode == 0, done.stderr
    [(branch, commit)] = uploads(checkout).items()
    assert UPLOAD.fullmatch(branch), branch
    remote = Path(git(checkout, "config", "remote.origin.pushurl"))
    assert git(remote, "rev-list", "--parents", "-n", "1", commit) == commit
    places = {
        f"{RUN}/home/before.png": b"\x89PNG before",
        f"{RUN}/home/after.png": b"\x89PNG after",
        f"{RUN}/flow.mp4": b"mp4 clip",
    }
    tree = git(remote, "ls-tree", "-r", commit).splitlines()
    assert {line.split("\t")[1]: line.split()[0] for line in tree} == dict.fromkeys(
        places, "100644"
    )
    for place, content in places.items():
        shown = subprocess.run(
            ["git", "-C", str(remote), "cat-file", "blob", f"{commit}:{place}"],
            capture_output=True,
            check=True,
        )
        assert shown.stdout == content
    raw = f"https://github.com/o/r/raw/{commit}"
    assert json.loads(done.stdout) == [
        f"![{RUN}/home/before.png]({raw}/{RUN}/home/before.png)",
        f"![{RUN}/home/after.png]({raw}/{RUN}/home/after.png)",
        f"[{RUN}/flow.mp4 (video)]({raw}/{RUN}/flow.mp4)",
    ]
    assert git(checkout, "status", "--porcelain") == status
    assert git(checkout, "ls-files", "--stage") == staged


def test_an_upload_refuses_what_publish_refuses_and_pushes_nothing(checkout: Path) -> None:
    oversize = Path(evidence(checkout, f"{RUN}/evidence/huge.png", b""))
    os.truncate(oversize, 50 * 1024 * 1024 + 1)
    (checkout / "shot.png").write_bytes(b"png")
    refused = {
        str(checkout / "shot.png"): "isn't a run's evidence",
        evidence(checkout, f"{RUN}/evidence/notes.txt", b"words"): "isn't a picture or a video",
        str(oversize): "is over 50 MB",
        evidence(checkout, "mine/evidence/a.png", b"png"): "isn't from a verify-atlas run",
    }

    for path, why in refused.items():
        done = publish(checkout, [path], upload=True)
        assert done.returncode != 0
        assert why in done.stderr, done.stderr
    assert uploads(checkout) == {}
