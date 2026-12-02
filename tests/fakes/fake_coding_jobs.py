"""The pretend cloud computer's coding jobs (`/coding/...`), with a pretend Atlas's coding agent:
a started job works until the test finishes it, as the service's `coding_jobs.py` answers.

    fake.coding_jobs["job-1"]                    # the job's receipt, as the service keeps it
    fake.finish_coding_job("job-1", branch="atlas/job-1", commits=[("abc…", "Fix it")],
                           summary="Fixed the login bug.")

A command that clones a repository into the home folder (`git clone …`, a coding job's checkout)
or makes a new one there (`git init …`, a greenfield job's) really runs, in a throwaway home
folder holding the files uploaded there, so the test can work in the clone as the coding agent
would: `fake.coding_checkout(job_id)` is the job's repository, put on its Work branch when the job
starts. A job finished without a `branch` reads it from there, as
the service does: the branch the repository is on, the commits there since the start, and, when its
Work branch moved, `work`, a bundle of it since the start (`~/coding-jobs/<job>.work.bundle`, its
digest and tip), which `/coding/file` then answers to the job's owner.

A follow-up to a working job is kept (`fake.coding_replies`) and waits for its turn's end, or,
interrupting, ends that turn first; one to an ended job works again, and a later task of the chat
naming the job's task (`from_task_id`) takes it over, as does a routine's later run naming an
earlier run's task and session (`from_session_id`). Cancel stops it, and so does its task's Stop;
a job `fake.finishing_as_cancelled(job_id, …)` names ends done as its cancel arrives instead, as
the service's watch can end a job just before. Another task asking for a job is refused (404), as
the service refuses it. With `fake.coding_running_limit` set, a start past that many jobs under way
waits its turn (`waiting`), as the service's does past `MOST_RUNNING`, and the oldest waiting job
starts working once one under way has ended; a waiting job cancelled never starts.

What was said in a job is kept as the service's transcript lines; `/coding/dump` writes them to
`~/coding-jobs/<job>.transcript.jsonl` among the files, and so does a job's end, its receipt
naming that path. The images and files a launch or reply hands over (home folder paths, `~/…` or
under /data/home) are checked as the service checks them, a .env-style name or one over 25 MB
refused (400), and what reached the coding agent is `fake.coding_attachments[job_id]`: each one's
name, its type when shown as an image, and its bytes.
"""

import hashlib
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import weakref
from pathlib import Path
from typing import Any, cast

import httpx

from tests.fakes.fake_cloud_computer_files import answer

type Json = dict[str, Any]

_SHA = re.compile(r"^[0-9a-f]{40}$")


class FakeCodingJobs:
    # The files the cloud computer holds, by path (the fake's file routes').
    _files: dict[str, bytes]

    def __init__(self) -> None:
        super().__init__()
        self.coding_jobs: dict[str, Json] = {}
        self.coding_replies: list[tuple[str, str]] = []
        self.coding_attachments: dict[str, list[Json]] = {}
        # What was said in each job, as transcript lines, and the follow-ups waiting on its turn.
        self._coding_said: dict[str, list[Json]] = {}
        self._coding_pending: dict[str, list[str]] = {}
        self._coding_owners: dict[str, tuple[str, str | None]] = {}
        self._coding_places: dict[str, Json] = {}
        self._done_as_cancelled: dict[str, str] = {}
        self._home: Path | None = None
        # How many jobs run at once before a start waits its turn; None never makes one wait.
        self.coding_running_limit: int | None = None

    def coding_checkout(self, job_id: str) -> Path:
        """The repository the job works in, in the throwaway home folder."""
        return self._in_home(self._coding_places[job_id]["directory"])

    def fail_coding_job(self, job_id: str, *, error: str, trouble: str | None = None) -> None:
        """End the job failed, with nothing committed: the user's own coding agent's `trouble`
        (not_installed, not_signed_in or bad_key) and its words, as the service ends it."""
        self.coding_jobs[job_id].update(
            state="failed", error=error, trouble=trouble, ended_at=2_000.0
        )

    def finishing_as_cancelled(self, job_id: str, *, summary: str) -> None:
        """The job's turn ends done, saying `summary`, just as its cancel arrives: the cancel
        answers that end."""
        self._done_as_cancelled[job_id] = summary

    def finish_coding_job(
        self,
        job_id: str,
        *,
        summary: str,
        branch: str | None = None,
        commits: list[tuple[str, str]] | None = None,
        state: str = "done",
        changes: dict[str, int] | None = None,
    ) -> None:
        work = None
        if branch is None:
            branch, commits, work = self._read_checkout(job_id)
        self._said(job_id, *self._coding_pending.pop(job_id, []))
        self._coding_said[job_id].append({"role": "assistant", "text": summary})
        self.coding_jobs[job_id].update(
            state=state,
            branch=branch,
            commits=[{"sha": sha, "subject": subject} for sha, subject in commits or []],
            summary=summary,
            ended_at=2_000.0,
            work=work,
            changes=changes,
            artifacts=self._artifacts(job_id, summary),
            transcript=self._dumped(job_id)["path"],
        )

    def _artifacts(self, job_id: str, summary: str) -> list[Json]:
        """The files in the checkout's `atlas-artifacts/` that `summary` names, kept among the
        files as the service keeps them."""
        place = self._coding_places.get(job_id)
        if place is None or not (self.coding_checkout(job_id) / "atlas-artifacts").is_dir():
            return []
        found: list[Json] = []
        for each in sorted((self.coding_checkout(job_id) / "atlas-artifacts").iterdir()):
            if each.name in summary:
                path = f"{place['directory']}/atlas-artifacts/{each.name}"
                self._files[path] = each.read_bytes()
                found.append(
                    {
                        "path": path,
                        "digest": hashlib.sha256(self._files[path]).hexdigest(),
                        "kind": "video" if each.suffix in (".mp4", ".webm") else "image",
                        "bytes": len(self._files[path]),
                    }
                )
        return found

    def _job_file(self, job: Json, body: Json) -> httpx.Response:
        """The job's Work branch bundle or one of its artifacts, as the service answers
        `/coding/file`: only those, pinned by their digest."""
        named = cast(list[Json | None], [job.get("work"), *(job.get("artifacts") or [])])
        content = self._files.get(body["path"])
        if body["path"] not in [each["path"] for each in named if each] or content is None:
            return answer(404, {"error": "That file is neither the job's work nor an artifact."})
        if hashlib.sha256(content).hexdigest() != body["expected_digest"]:
            return answer(409, {"error": "The intended attachment changed."})
        return httpx.Response(200, content=content)

    def said_in_coding_job(self, job_id: str, text: str, *, tools: list[Json]) -> None:
        """The coding agent says `text` in the working job, having run `tools`."""
        self._coding_said[job_id].append({"role": "assistant", "text": text, "tools": tools})

    def _transcript(self, job_id: str) -> Json:
        """The job's transcript as the service answers it (`CodingTranscript`)."""
        entries = [
            {"role": line["role"], "text": line["text"], "tools": line.get("tools", [])}
            for line in self._coding_said.get(job_id, [])
        ]
        return {"job_id": job_id, "entries": entries, "cut": False}

    def _said(self, job_id: str, *texts: str) -> None:
        self._coding_said.setdefault(job_id, []).extend(
            {"role": "user", "text": text} for text in texts
        )

    def _dumped(self, job_id: str) -> Json:
        """The job's transcript written among the files, as the service writes it."""
        path = f"~/coding-jobs/{job_id}.transcript.jsonl"
        lines = self._coding_said.get(job_id, [])
        self._files[path] = "".join(json.dumps(line) + "\n" for line in lines).encode()
        return {"job_id": job_id, "path": path, "bytes": len(self._files[path])}

    def _attached(self, body: Json) -> list[Json] | httpx.Response:
        """What the request hands over, checked as the service checks it."""
        handed: list[Json] = []
        for path, image in [(p, True) for p in body.get("images", [])] + [
            (p, False) for p in body.get("files", [])
        ]:
            named = path.removeprefix("file://").replace("/data/home/", "~/", 1)
            name = named.rsplit("/", 1)[-1]
            content = self._files.get(named)
            if content is None:
                return answer(404, {"error": f"{path} isn't in the cloud computer's home folder."})
            if name == ".env" or name.startswith(".env.") or name.endswith(".env"):
                return answer(400, {"error": f"{name} is a .env-style file: it isn't handed over."})
            if len(content) > 25_000_000:
                return answer(400, {"error": f"{name} is over 25 MB."})
            shown = mimetypes.guess_type(name)[0] if image else None
            handed.append({"name": name, "image": shown, "content": content})
        return handed

    def _coding_command(self, command: str) -> None:
        """Run a coding job's checkout, or its new repository, for real in the throwaway home
        folder."""
        if "git clone " not in command and "git init " not in command:
            return
        home = self._home_folder()
        for name, content in self._files.items():
            if name.startswith("~/"):
                (home / name[2:]).parent.mkdir(parents=True, exist_ok=True)
                (home / name[2:]).write_bytes(content)
        subprocess.run(
            ["/bin/sh", "-c", command],
            cwd=home,
            check=True,
            capture_output=True,
            env={**os.environ, "HOME": str(home), "GIT_CONFIG_GLOBAL": "/dev/null"},
        )

    def _home_folder(self) -> Path:
        if self._home is None:
            self._home = Path(tempfile.mkdtemp(prefix="fake-cloud-home-"))
            weakref.finalize(self, shutil.rmtree, self._home, True)
        return self._home

    def _in_home(self, path: str) -> Path:
        return self._home_folder() / path.removeprefix("~/")

    def _git(self, job_id: str, *arguments: str, check: bool = True) -> str:
        return subprocess.run(
            ["git", *arguments],
            cwd=self.coding_checkout(job_id),
            check=check,
            capture_output=True,
            text=True,
            env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"},
        ).stdout

    def _put_on_work_branch(self, job_id: str) -> None:
        place = self._coding_places[job_id]
        if not (self.coding_checkout(job_id) / ".git").exists():
            return
        self._git(job_id, "switch", "-q", "-c", place["work_branch"])
        head = self._git(job_id, "rev-parse", "-q", "--verify", "HEAD", check=False).strip()
        place["before"] = head if _SHA.match(head) else None

    def _read_checkout(self, job_id: str) -> tuple[str, list[tuple[str, str]], Json | None]:
        place = self._coding_places[job_id]
        before = place.get("before")
        branch = self._git(job_id, "rev-parse", "--abbrev-ref", "HEAD").strip()
        since = f"{before}..HEAD" if before else "HEAD"
        logged = self._git(job_id, "log", "--reverse", "--format=%H%x09%s", since)
        commits = [
            (sha, subject)
            for sha, _, subject in (line.partition("\t") for line in logged.splitlines())
        ]
        work_branch = place["work_branch"]
        tip = self._git(job_id, "rev-parse", f"refs/heads/{work_branch}").strip()
        if tip == before:
            return branch, commits, None
        path = f"~/coding-jobs/{job_id}.work.bundle"
        self._in_home(path).parent.mkdir(parents=True, exist_ok=True)
        excluded = [f"^{before}"] if before else []
        self._git(
            job_id,
            "bundle",
            "create",
            "-q",
            str(self._in_home(path)),
            f"refs/heads/{work_branch}",
            *excluded,
        )
        bundle = self._in_home(path).read_bytes()
        self._files[path] = bundle
        work = {"path": path, "digest": hashlib.sha256(bundle).hexdigest(), "tip": tip}
        return branch, commits, work

    def _coding_task_stopped(self, task_id: str) -> None:
        """The task's Stop or deletion ends its working jobs, as it stops their server."""
        for job_id, (_, owner) in self._coding_owners.items():
            if owner == task_id and self.coding_jobs[job_id]["ended_at"] is None:
                self.coding_jobs[job_id].update(state="stopped", ended_at=2_000.0)

    def _next_turns(self) -> None:
        """Start the oldest waiting jobs while fewer than the limit are under way."""
        limit = self.coding_running_limit
        jobs = self.coding_jobs.values()
        for job in [each for each in jobs if each["state"] == "waiting"]:
            if limit is None or sum(each["state"] in ("starting", "working") for each in jobs) >= (
                limit
            ):
                return
            job["state"] = "working"

    def _coding_route(self, path: str, body: Json) -> httpx.Response | None:
        if not path.startswith("/coding/") or path == "/coding/sign-in":
            return None
        self._next_turns()
        job_id = body["job_id"]
        owner = (body["session_id"], body.get("task_id"))
        handed = self._attached(body) if path in ("/coding/start", "/coding/reply") else []
        if isinstance(handed, httpx.Response):
            return handed
        if path == "/coding/reply" and (taken_from := body.get("from_task_id")):
            held = (body.get("from_session_id") or body["session_id"], taken_from)
            if self._coding_owners.get(job_id) != held:
                return answer(404, {"error": "No coding job of that id belongs to that task."})
            if self.coding_jobs[job_id]["ended_at"] is None:
                return answer(409, {"error": "The job is still working for its task."})
            self._coding_owners[job_id] = owner
        if path == "/coding/start" and job_id not in self.coding_jobs:
            self.coding_attachments[job_id] = handed
            self._said(job_id, body["prompt"])
            self._coding_owners[job_id] = owner
            self._coding_places[job_id] = {
                "directory": body["directory"],
                "work_branch": body["work_branch"],
            }
            self._put_on_work_branch(job_id)
            under_way = [
                each
                for each in self.coding_jobs.values()
                if each["state"] in ("starting", "working", "waiting")
            ]
            limit = self.coding_running_limit
            self.coding_jobs[job_id] = {
                "job_id": job_id,
                "state": "waiting" if limit is not None and len(under_way) >= limit else "starting",
                "branch": None,
                "commits": [],
                "summary": "",
                "error": None,
                "started_at": 1_000.0,
                "ended_at": None,
                "work": None,
            }
        if self._coding_owners.get(job_id) != owner:
            return answer(404, {"error": "No coding job of that id belongs to this task."})
        job = self.coding_jobs[job_id]
        if path == "/coding/transcript":
            return answer(200, self._transcript(job_id))
        if path == "/coding/dump":
            return answer(200, self._dumped(job_id))
        if path == "/coding/file":
            return self._job_file(job, body)
        if path == "/coding/reply":
            self.coding_replies.append((job_id, body["text"]))
            self.coding_attachments[job_id] += handed
            if job["ended_at"] is not None:
                self._said(job_id, body["text"])
                job.update(state="working", ended_at=None)
            elif body.get("mode") == "interrupt":
                aborted = {"role": "assistant", "text": "", "error": "MessageAbortedError"}
                self._coding_said[job_id].append(aborted)
                self._said(job_id, *self._coding_pending.pop(job_id, []), body["text"])
            else:
                self._coding_pending.setdefault(job_id, []).append(body["text"])
        elif path == "/coding/cancel" and job["ended_at"] is None:
            if (summary := self._done_as_cancelled.pop(job_id, None)) is not None:
                self.finish_coding_job(job_id, summary=summary)
            else:
                job.update(state="stopped", ended_at=2_000.0)
        elif path == "/coding/start" and job["state"] == "starting":
            answered = answer(200, dict(job))
            job["state"] = "working"
            return answered
        return answer(200, dict(job))
