"""The pretend GitHub's git: acme/private as a real repository served over git's smart HTTP
(`https://github.com/acme/private.git/...`), as GitHub serves it, to a request carrying the user
token GitHub's sign-in gives (`x-access-token` and the token, as Basic auth); any other gets 401.

    fake.git.log("main")                 # the subjects on a branch, newest first
    fake.git.tip("atlas/job-1")          # a branch's commit, None when there is none
    fake.git.commit("atlas/job-1", {"notes.md": b"…"}, "Someone else's push")

It starts with three commits on `main`. `fake.git.services` holds each git service asked
(`git-upload-pack`, `git-receive-pack`), in order. A Repository the pretend GitHub makes
(`POST /user/repos`) is a `GitHubGit` of its own at its path, with GitHub's one first commit when
asked to start with a README.
"""

import base64
import os
import shutil
import subprocess
import tempfile
import weakref
from pathlib import Path

import httpx

TOKEN = "server-only-github-token"
REPOSITORY = "/acme/private.git"
HISTORY = ("Start the site", "Add the login page", "Fix the header")
_SERVICES = ("git-upload-pack", "git-receive-pack")


def run_git(folder: Path, *arguments: str, given: bytes | None = None) -> bytes:
    """`git` in `folder`, as someone whose name is on the pretend's own commits."""
    named = {
        "GIT_AUTHOR_NAME": "Octocat",
        "GIT_AUTHOR_EMAIL": "octocat@example.com",
        "GIT_COMMITTER_NAME": "Octocat",
        "GIT_COMMITTER_EMAIL": "octocat@example.com",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    return subprocess.run(
        ["git", *arguments],
        cwd=folder,
        input=given,
        capture_output=True,
        check=True,
        env={**os.environ, **named},
    ).stdout


class GitHubGit:
    def __init__(self, path: str = REPOSITORY, history: tuple[str, ...] = HISTORY) -> None:
        self.path = path
        self._root = Path(tempfile.mkdtemp(prefix="fake-github-git-"))
        weakref.finalize(self, shutil.rmtree, self._root, True)
        self.bare = self._root / "repository.git"
        self.services: list[str] = []
        run_git(self._root, "init", "-q", "--bare", "-b", "main", str(self.bare))
        for number, subject in enumerate(history):
            self.commit(
                "main", {"README.md": f"# Acme site, version {number + 1}\n".encode()}, subject
            )

    def commit(self, branch: str, files: dict[str, bytes], subject: str) -> str:
        """A commit of `files` on `branch` (made from `main` when it is new); its sha."""
        work = self._root / "work"
        if not work.exists():
            run_git(self._root, "init", "-q", "-b", "main", str(work))
        if self.tip(branch) is not None:
            run_git(work, "fetch", "-q", str(self.bare), f"{branch}:refs/remotes/b")
            run_git(work, "checkout", "-q", "-B", branch, "refs/remotes/b")
        elif self.tip("main") is not None:
            run_git(work, "fetch", "-q", str(self.bare), "main:refs/remotes/b")
            run_git(work, "checkout", "-q", "-B", branch, "refs/remotes/b")
        else:
            run_git(work, "checkout", "-q", "-B", branch)
        for path, content in files.items():
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            (work / path).write_bytes(content)
        run_git(work, "add", "-A")
        run_git(work, "commit", "-qm", subject)
        run_git(work, "push", "-q", "-f", str(self.bare), f"HEAD:refs/heads/{branch}")
        return run_git(work, "rev-parse", "HEAD").decode().strip()

    def tip(self, branch: str) -> str | None:
        found = subprocess.run(
            ["git", "rev-parse", "-q", "--verify", f"refs/heads/{branch}"],
            cwd=self.bare,
            capture_output=True,
        )
        return found.stdout.decode().strip() or None

    def log(self, branch: str) -> list[str]:
        return run_git(self.bare, "log", "--format=%s", branch).decode().split("\n")[:-1]

    def files(self, branch: str) -> list[str]:
        return run_git(self.bare, "ls-tree", "-r", "--name-only", branch).decode().split()

    def answer(self, request: httpx.Request) -> httpx.Response | None:
        """GitHub's answer to a git request for this Repository; None for any other path."""
        path = request.url.path
        if not path.startswith(self.path + "/"):
            return None
        expected = "Basic " + base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()
        if request.headers.get("authorization") != expected:
            return httpx.Response(401, text="Invalid username or token.")
        asked = path.removeprefix(self.path + "/")
        if asked == "info/refs" and request.url.params.get("service") in _SERVICES:
            service = request.url.params["service"]
            advertised = run_git(
                self._root,
                service.removeprefix("git-"),
                "--stateless-rpc",
                "--advertise-refs",
                str(self.bare),
            )
            line = f"# service={service}\n".encode()
            return httpx.Response(
                200,
                content=b"%04x" % (len(line) + 4) + line + b"0000" + advertised,
                headers={"content-type": f"application/x-{service}-advertisement"},
            )
        if asked in _SERVICES and request.method == "POST":
            self.services.append(asked)
            answered = run_git(
                self._root,
                asked.removeprefix("git-"),
                "--stateless-rpc",
                str(self.bare),
                given=request.content,
            )
            return httpx.Response(
                200, content=answered, headers={"content-type": f"application/x-{asked}-result"}
            )
        return httpx.Response(404, text="Not Found")
