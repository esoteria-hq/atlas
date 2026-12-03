"""Moves each picture upload a cloud session pushed to a branch `evidence-upload/<name>` under
`refs/evidence/<name>`, at the same commit, and deletes the branch, so a plain `git fetch` stops
downloading it and every link to it still shows
(docs/adr/2026-11-19-a-cloud-session-uploads-pr-pictures-through-a-transient-branch.md).

Only what `verify-atlas publish` makes moves: a commit with no parent holding only pictures and
videos under `<run id>/…`, each within publish's size limit. Anything else is left as it is, the
reason in the log as a warning.

    uv run --frozen --only-group pr-checks python scripts/move_evidence_uploads.py
        every upload on origin (CI's schedule)
    PR_BODY=... (the same) --linked
        the uploads a PR's description links (CI on a pull request)
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from check_pr_evidence import RUN_ID

# publish.mjs's PICTURES, VIDEOS and MAX_BYTES (tests/scripts/test_move_evidence_uploads.py).
KINDS = {".png", ".jpg", ".jpeg", ".gif", ".mp4", ".webm"}
MAX_BYTES = 50 * 1024 * 1024
UPLOADS = "refs/heads/evidence-upload/"
NAME = re.compile(rf"{RUN_ID.pattern}-[0-9a-f]{{6}}")
PLACE = re.compile(rf"{RUN_ID.pattern}/.+", re.DOTALL)
LINKED = re.compile(r"/raw/([0-9a-f]{40})/")


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def uploads(remote: str, repo: Path) -> dict[str, str]:
    """Each upload branch's name after `evidence-upload/`, and its commit."""
    listed = _git(repo, "ls-remote", remote, f"{UPLOADS}*")
    return {
        ref.removeprefix(UPLOADS): commit
        for commit, ref in (line.split("\t") for line in listed.splitlines())
    }


def problem(name: str, commit: str, repo: Path) -> str | None:
    """Why the upload isn't one `verify-atlas publish` makes; None when it is."""
    if not NAME.fullmatch(name):
        return "its name isn't <run id>-<6 hex>, as publish names one"
    if _git(repo, "rev-list", "--parents", "-n", "1", commit).split()[1:]:
        return "its commit has a parent"
    listed = _git(repo, "ls-tree", "-r", "-l", "-z", "--full-tree", commit).strip("\0")
    if not listed:
        return "its commit holds no files"
    for entry in listed.split("\0"):
        about, path = entry.split("\t", 1)
        mode, kind, _, size = about.split()
        if (mode, kind) != ("100644", "blob"):
            return f"{path} isn't a plain file"
        if not PLACE.fullmatch(path) or Path(path).suffix.lower() not in KINDS:
            return f"{path} isn't a picture or video under a run id"
        if int(size) > MAX_BYTES:
            return f"{path} is over publish's limit of 50 MB"
    return None


def move_uploads(remote: str, *, repo: Path, linked_by: str | None = None) -> int:
    """Moves every upload on `remote`, or only those whose commit `linked_by` links; 1 when a move
    GitHub accepted for checking then failed, else 0. Another mover may run at the same time: an
    upload it moved first counts as moved, so neither waits for the other."""
    found = uploads(remote, repo)
    if linked_by is not None:
        wanted = set(LINKED.findall(linked_by))
        found = {name: commit for name, commit in found.items() if commit in wanted}
    if not found:
        print("No picture uploads to move.")
        return 0
    _git(repo, "fetch", "--quiet", "--no-tags", remote, *found.values())
    failed = 0
    for name, commit in sorted(found.items()):
        if why := problem(name, commit, repo):
            print(f"::warning::Left {UPLOADS}{name} as it is: {why}.")
            continue
        moved = subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "push",
                "--atomic",
                "--no-verify",
                f"--force-with-lease={UPLOADS}{name}:{commit}",
                remote,
                f"{commit}:refs/evidence/{name}",
                f":{UPLOADS}{name}",
            ],
            capture_output=True,
            text=True,
        )
        if not moved.returncode:
            print(f"Moved {UPLOADS}{name} to refs/evidence/{name} at {commit}.")
            continue
        now = _git(repo, "ls-remote", remote, f"refs/evidence/{name}", f"{UPLOADS}{name}")
        if now == f"{commit}\trefs/evidence/{name}":
            print(f"{UPLOADS}{name} was already moved to refs/evidence/{name} at {commit}.")
        else:
            failed = 1
            print(f"::error::Couldn't move {UPLOADS}{name}: {moved.stderr.strip()}")
    return failed


def main(argv: list[str]) -> int:
    if argv == ["--linked"]:
        return move_uploads("origin", repo=Path.cwd(), linked_by=os.environ.get("PR_BODY", ""))
    if not argv:
        return move_uploads("origin", repo=Path.cwd())
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
