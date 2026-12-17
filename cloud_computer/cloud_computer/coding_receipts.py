"""What every coding agent's jobs share (Atlas's coding agent's, `coding_jobs.py`; the user's own
coding agents', `own_agent_jobs.py`), used by each as a part of its own, never as a base class.
A job's commands see no login, so its pushes go through the server:
docs/adr/2026-11-07-a-coding-jobs-pushes-go-through-the-server-and-its-pull-request-needs-no-card.md
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
import shlex
import stat
import time
from collections.abc import AsyncGenerator, Callable, Coroutine, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from cloud_computer import command_secrets
from cloud_computer.coding_files import (
    FOLDER,
    Delivered,
    artifacts,
    checked,
    deliver,
    transcript_path,
    write_transcript,
)
from cloud_computer.coding_pictures import named_in
from cloud_computer.contracts import CommandStatusRequest, ManagedCommand
from cloud_computer.contracts_coding import (
    CodingArtifact,
    CodingChanges,
    CodingDiff,
    CodingDiffFile,
    CodingDump,
    CodingJob,
    CodingJobFile,
    CodingJobReply,
    CodingJobRequest,
    CodingJobStart,
    CodingTranscript,
    CodingWork,
    Commit,
    ToolStep,
    TranscriptEntry,
)
from cloud_computer.files import Artifact, Conflict, FileRefusal, NoSuchFile
from cloud_computer.terminal import Terminal
from cloud_computer.workspaces import Workspaces

MOST_RUNNING = 6
MOST_ENTRIES = 400
MOST_WORDS = 20_000
MOST_OUTPUT = 4_000
MOST_DIFF = 20_000
ENDED = frozenset({"done", "failed", "stopped", "unknown"})
WORK_FOLDER = FOLDER
LOST = "The coding agent stopped answering; how far it got is in the transcript."
NEVER_STARTED = (
    "The cloud computer restarted while the job waited for another to finish, so it never"
    " started; launch it again."
)
UNEXPECTED = (
    "Something went wrong on the cloud computer while the coding job ran; how far it got is in"
    " its transcript."
)
_SHA = re.compile(r"^[0-9a-f]{40}$")
# git's own name for a tree with nothing in it, which a repository with no commit yet started at.
_EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
# A line of `git diff --numstat`: lines added and removed ("-" for a binary file), then its path.
_NUMSTAT = re.compile(r"^(\d+|-)\t(\d+|-)\t.+$", re.MULTILINE)
_NUMSTAT_FILE = re.compile(r"^(\d+|-)\t(\d+|-)\t(.+)$", re.MULTILINE)
_READ_ONLY_GIT = "-c core.hooksPath=/dev/null -c core.fsmonitor=false -c log.showSignature=false"
MAX_PATCH_CHARS = 120_000

type Work = Coroutine[Any, Any, None]
type Failed = Callable[[str], Work]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Held:
    """A job's lock, held: `JobLocks.hold` makes one, and a step that takes it runs inside it."""

    job_id: str


class JobLocks:
    """One lock per job, holding its watch's last look and end, a follow-up and a cancel apart: a
    job ends once, a follow-up is either in the turn the watch then sees or told after the end,
    and a cancel that waited on an end answers that end."""

    def __init__(self) -> None:
        self._locks: dict[str, asyncio.Lock] = {}

    @contextlib.asynccontextmanager
    async def hold(self, job_id: str) -> AsyncGenerator[Held]:
        async with self._locks.setdefault(job_id, asyncio.Lock()):
            yield Held(job_id)


class Receipts:
    def __init__(
        self, terminal: Terminal, workspaces: Workspaces, records: Path, failed: Failed
    ) -> None:
        """The receipts of one coding agent's jobs, kept in `records`; `failed` ends a job whose
        watch broke, as its coding agent ends one."""
        self._terminal = terminal
        self._workspaces = workspaces
        self._records = records
        self._failed = failed
        self._driving: dict[str, asyncio.Task[None]] = {}
        self._waiting: dict[str, asyncio.Future[None]] = {}
        self._hidden: dict[str, set[str]] = {}

    async def start(
        self,
        request: CodingJobStart,
        fields: dict[str, Any],
        first: Callable[[dict[str, Any], list[Delivered]], Work],
    ) -> CodingJob:
        """Start the job, its receipt holding the coding agent's own `fields`, and drive `first` on
        it once its turn comes; or answer its receipt when this very start came before."""
        asked = _digest(request.prompt)
        if (earlier := self.read(request.job_id)) is not None:
            if _owner(earlier) != _owner(request.model_dump()) or earlier["asked"] != asked:
                raise Conflict("That coding job's id already belongs to other work.")
            return answer(earlier)
        directory = self._directory(request)
        handed = self.handed(request, directory)
        record: dict[str, Any] = {
            **_owner(request.model_dump()),
            "job_id": request.job_id,
            "folder": request.folder,
            "directory": str(directory),
            "work_branch": request.work_branch,
            "asked": asked,
            "state": "starting",
            "started_at": time.time(),
            "ended_at": None,
            "branch": None,
            "commits": [],
            "summary": "",
            "error": None,
            "before": None,
            "prepared": False,
            **fields,
        }
        job_id = request.job_id
        self.take_turn(record, lambda: first(self.loaded(job_id), handed))
        return answer(record)

    def take_turn(self, record: dict[str, Any], work: Callable[[], Work]) -> None:
        """Save the job `starting` and drive `work` on it, when fewer than `MOST_RUNNING` of this
        coding agent's jobs run and none waits before it; else save it `waiting` and drive `work`
        once a running job's end lets it in, oldest first."""
        job_id = record["job_id"]
        waits = bool(self._waiting) or self._running() >= MOST_RUNNING
        record["state"] = "waiting" if waits else "starting"
        self.save(record)
        if not waits:
            self.drive(job_id, work())
            return
        turn = asyncio.get_running_loop().create_future()
        self._waiting[job_id] = turn
        self.drive(job_id, self._waited(job_id, turn, work))

    async def _waited(
        self, job_id: str, turn: asyncio.Future[None], work: Callable[[], Work]
    ) -> None:
        try:
            await turn
        finally:
            self._waiting.pop(job_id, None)
        record = self.loaded(job_id)
        record["state"] = "starting"
        self.save(record)
        await work()

    def _running(self) -> int:
        return sum(
            not task.done() for job_id, task in self._driving.items() if job_id not in self._waiting
        )

    def _let_in(self) -> None:
        for job_id, turn in list(self._waiting.items()):
            if self._running() >= MOST_RUNNING:
                return
            del self._waiting[job_id]
            if not turn.done():
                turn.set_result(None)

    def handed(self, request: CodingJobStart | CodingJobReply, repository: Path) -> list[Delivered]:
        """The request's attachments, checked whole and then copied into the job's repository."""
        files = self._workspaces.files(request.task_id, request.folder)
        attached = checked(files, request.images, request.files)
        return deliver(self._workspaces.home(), repository, attached)

    def transcript(
        self,
        request: CodingJobRequest,
        messages: list[dict[str, Any]],
        *,
        diff: str | None = None,
    ) -> CodingTranscript:
        repository = str(self.owned(request)["directory"])
        found, cut = entries(self._hiding(request.job_id, messages), repository)
        return CodingTranscript(job_id=request.job_id, entries=found, cut=cut, diff=diff)

    async def transcript_diff(self, record: dict[str, Any]) -> str | None:
        """Unified git diff since the job started, redacted and capped to `MOST_DIFF`."""
        if not _prepared(record):
            return None
        since = record["before"] or _EMPTY_TREE
        ran = await self._terminal.run(
            record["session_id"],
            f"cd {shlex.quote(record['directory'])}"
            f" && git diff --no-ext-diff --no-textconv {since}",
            120,
            record["task_id"],
            folder=record["folder"],
            coding_job=True,
        )
        if ran.exit_code != 0 or not ran.output.strip():
            return None
        shown = self._hiding(record["job_id"], ran.output)
        return _within_repository(shown, str(record["directory"]))[:MOST_DIFF]

    def dump(self, request: CodingJobRequest, messages: list[dict[str, Any]]) -> CodingDump:
        said = self._hiding(request.job_id, messages)
        written = write_transcript(self._workspaces.home(), request.job_id, said)
        return CodingDump(
            job_id=request.job_id, path=transcript_path(request.job_id), bytes=written
        )

    def hide(self, job_id: str, values: Iterable[str]) -> None:
        """Hide `values` (secrets the job's coding agent was given) in all the job saves from now
        on, until its end is written."""
        self._hidden.setdefault(job_id, set()).update(value for value in values if value)

    def scrub_file(self, job_id: str, folder: Path, name: str) -> None:
        """Replace any hidden secret of `job_id` in `folder / name` in place."""
        hidden = self._hidden.get(job_id)
        if not hidden:
            return
        flags = os.O_RDONLY | os.O_NOFOLLOW
        try:
            dir_fd = os.open(folder, flags | os.O_DIRECTORY)
        except OSError:
            return
        try:
            fd = os.open(name, flags | os.O_NONBLOCK, dir_fd=dir_fd)
        except OSError:
            return
        finally:
            os.close(dir_fd)
        with os.fdopen(fd, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                return
            raw = file.read()
        text = raw.decode("utf-8", errors="surrogateescape")
        cleaned = self._hiding(job_id, text)
        if cleaned != text:
            target = folder / name
            tmp = target.with_name(f".{name}.{os.getpid()}.tmp")
            tmp.write_bytes(cleaned.encode("utf-8", errors="surrogateescape"))
            tmp.replace(target)

    def _hiding[Said](self, job_id: str, said: Said) -> Said:
        return cast(Said, _hidden_in(said, self._hidden.get(job_id, set())))

    def drive(self, job_id: str, work: Work) -> None:
        """Run `work` on the job, its watch from then on; one that breaks on an error nobody
        foresaw ends the job failed."""
        task = asyncio.create_task(self._guarded(job_id, work))
        self._driving[job_id] = task

        def done(_: asyncio.Task[None]) -> None:
            if self._driving.get(job_id) is task:
                del self._driving[job_id]
            self._let_in()

        task.add_done_callback(done)

    async def _guarded(self, job_id: str, work: Work) -> None:
        try:
            await work
        except Exception:
            logger.exception("coding job %s's watch broke", job_id)
            try:
                await self._failed(job_id)
            except Exception:
                logger.exception("coding job %s couldn't end as its coding agent ends it", job_id)
                record = self.read(job_id)
                if record is not None and record["state"] not in ENDED:
                    record.update(state="failed", ended_at=time.time(), error=UNEXPECTED)
                    self.save(record)

    async def stop_driving(self, job_id: str) -> None:
        """Stop watching the job, waiting until its watch is gone."""
        if (driving := self._driving.pop(job_id, None)) is not None:
            driving.cancel()
            await asyncio.gather(driving, return_exceptions=True)

    def recover(self, watch: Callable[[str], Work]) -> None:
        """Watch again (`watch`) the jobs a restart left working; one left starting never got its
        turn going, and one left waiting never started."""
        for path in self._records.glob("*.json"):
            if path.name.endswith(".transcript.json"):
                continue
            record = json.loads(path.read_text())
            if record["state"] == "working":
                self.drive(record["job_id"], watch(record["job_id"]))
            elif record["state"] in ("starting", "waiting"):
                error = LOST if record["state"] == "starting" else NEVER_STARTED
                record.update(state="unknown", ended_at=time.time(), error=error)
                self.save(record)

    async def aclose(self) -> None:
        """Stop watching; the jobs' commands are the terminal's and outlive the service."""
        for task in self._driving.values():
            task.cancel()
        await asyncio.gather(*self._driving.values(), return_exceptions=True)

    async def end(
        self,
        record: dict[str, Any],
        state: str,
        messages: list[dict[str, Any]],
        *,
        error: str | None = None,
    ) -> None:
        """Write the job's receipt as it ended, and its transcript beside it, each with the job's
        secrets hidden, which are then forgotten."""
        messages = self._hiding(record["job_id"], messages)
        error = self._hiding(record["job_id"], error)
        if messages:
            _write(self._transcript_path(record["job_id"]), messages[-MOST_ENTRIES:])
            try:
                write_transcript(self._workspaces.home(), record["job_id"], messages)
                record["transcript"] = transcript_path(record["job_id"])
            except (FileRefusal, OSError):
                pass
        branch, commits = await self._commits(record)
        commits = self._hiding(record["job_id"], commits)
        last = said(messages[-1]) if messages else ""
        summary = last[:MOST_WORDS] or record["summary"]
        named = named_in(Path(record["directory"]), summary, record.get("named") or [])
        record.update(
            state=state,
            ended_at=time.time(),
            branch=branch or record["branch"],
            commits=commits or record["commits"],
            summary=summary,
            error=error,
            work=await self._work(record),
            changes=await self._changes(record) or record.get("changes"),
            named=named,
            artifacts=self._artifacts(record, named),
        )
        self.save(record)
        self._hidden.pop(record["job_id"], None)

    async def progress(self, record: dict[str, Any]) -> None:
        record.update(
            changes=await self._changes(record) or record.get("changes"),
            artifacts=self._artifacts(record, None),
        )
        self.save(record)

    def kept_transcript(self, job_id: str) -> list[dict[str, Any]]:
        kept = self._transcript_path(job_id)
        return cast(list[dict[str, Any]], json.loads(kept.read_text()) if kept.is_file() else [])

    async def prepare(self, record: dict[str, Any]) -> str | None:
        """Put the repository on the job's Work branch; where it stood, None for no commit yet.
        The caller keeps it as the job's `before`, with `prepared` set."""
        branch = record["work_branch"]
        switch = (
            f"{{ git switch -q -c {shlex.quote(branch)} 2>/dev/null"
            f" || git switch -q {shlex.quote(branch)}; }} && "
            if branch
            else ""
        )
        ran = await self._terminal.run(
            record["session_id"],
            f"cd {shlex.quote(record['directory'])} && {switch}"
            "{ git rev-parse -q --verify HEAD || true; }",
            120,
            record["task_id"],
            folder=record["folder"],
            coding_job=True,
        )
        if ran.exit_code != 0:
            raise FileRefusal(f"The repository couldn't be prepared: {ran.output[-2000:]}")
        last = ran.output.strip().splitlines()[-1:] or [""]
        return last[0] if _SHA.match(last[0]) else None

    async def command(
        self, record: dict[str, Any], command_id: str | None
    ) -> ManagedCommand | None:
        if command_id is None:
            return None
        try:
            return await self._terminal.status(
                CommandStatusRequest(
                    session_id=record["session_id"],
                    trigger=record["trigger"],
                    task_id=record["task_id"],
                    command_id=command_id,
                )
            )
        except NoSuchFile:
            return None

    def read(self, job_id: str) -> dict[str, Any] | None:
        file = self._path(job_id)
        return json.loads(file.read_text()) if file.is_file() else None

    def loaded(self, job_id: str) -> dict[str, Any]:
        record = self.read(job_id)
        assert record is not None
        return record

    def save(self, record: dict[str, Any]) -> None:
        _write(self._path(record["job_id"]), record)

    def owned(self, request: CodingJobRequest) -> dict[str, Any]:
        record = self.read(request.job_id)
        if record is None or _owner(record) != _owner(request.model_dump()):
            raise NoSuchFile("No coding job of that id belongs to this task.")
        return record

    def output(self, request: CodingJobFile) -> Artifact:
        """The job's Work branch bundle or an artifact its receipt names, read as its task reads
        its own file: only those, pinned by the digest the receipt gave."""
        record = self.owned(request)
        named = cast(list[dict[str, Any]], [record.get("work"), *(record.get("artifacts") or [])])
        if request.path not in {each["path"] for each in named if each}:
            raise NoSuchFile("That file is neither the coding job's work nor one of its artifacts.")
        files = self._workspaces.files(record["task_id"], record["folder"])
        return files.artifact(request.path, request.expected_digest)

    def taken_over(self, request: CodingJobReply) -> dict[str, Any]:
        """The job `from_task_id` holds in the asking session (or in `from_session_id`, a routine's
        earlier run), made the asking task's; refused while its turn goes on, as that turn's
        command is the other task's."""
        record = self.read(request.job_id)
        if (
            record is None
            or record["session_id"] != (request.from_session_id or request.session_id)
            or record["task_id"] != request.from_task_id
        ):
            raise NoSuchFile("No coding job of that id belongs to that task in this chat.")
        if record["state"] not in ENDED:
            raise Conflict("The job is still working for the task that started its turn.")
        record.update(
            session_id=request.session_id,
            trigger=request.trigger,
            task_id=request.task_id,
            folder=request.folder,
        )
        return record

    async def _commits(self, record: dict[str, Any]) -> tuple[str | None, list[dict[str, str]]]:
        if not _prepared(record):
            return None, []
        since = f"{record['before']}..HEAD" if record["before"] else "HEAD"
        ran = await self._terminal.run(
            record["session_id"],
            f"cd {shlex.quote(record['directory'])} && git rev-parse --abbrev-ref HEAD && "
            f"git log --reverse --format=%H%x09%s {since}",
            120,
            record["task_id"],
            folder=record["folder"],
            coding_job=True,
        )
        if ran.exit_code != 0:
            return None, []
        branch, *logged = ran.output.splitlines()
        commits = [
            {"sha": sha, "subject": subject}
            for sha, _, subject in (line.partition("\t") for line in logged)
            if _SHA.match(sha)
        ]
        return branch.strip() or None, commits

    async def _work(self, record: dict[str, Any]) -> dict[str, str] | None:
        branch, before = record["work_branch"], record["before"]
        if not branch or not _prepared(record):
            return None
        path = f"~/{WORK_FOLDER}/{record['job_id']}.work.bundle"
        bundle = self._workspaces.home() / WORK_FOLDER / f"{record['job_id']}.work.bundle"
        ref = shlex.quote(f"refs/heads/{branch}")
        ran = await self._terminal.run(
            record["session_id"],
            f"cd {shlex.quote(record['directory'])} && mkdir -p {shlex.quote(str(bundle.parent))}"
            f" && rm -f -- {shlex.quote(str(bundle))} && tip=$(git rev-parse -q --verify {ref})"
            f' && echo "$tip" && if [ "$tip" != {shlex.quote(before or "")} ]; then'
            f" git bundle create -q {shlex.quote(str(bundle))} {ref}"
            f"{' ^' + before if before else ''}; fi",
            120,
            record["task_id"],
            folder=record["folder"],
            coding_job=True,
        )
        tip = (ran.output.strip().splitlines() or [""])[0]
        if ran.exit_code != 0 or not _SHA.match(tip) or tip == before:
            return None
        try:
            kept = self._workspaces.files(record["task_id"], record["folder"]).artifact(path)
        except (FileRefusal, NoSuchFile, Conflict):
            return None
        return {"path": path, "digest": kept.digest, "tip": tip}

    async def _changes(self, record: dict[str, Any]) -> dict[str, int] | None:
        if not _prepared(record):
            return None
        since = record["before"] or _EMPTY_TREE
        ran = await self._terminal.run(
            record["session_id"],
            f"cd {shlex.quote(record['directory'])} && git diff --numstat {since}",
            120,
            record["task_id"],
            folder=record["folder"],
            coding_job=True,
        )
        if ran.exit_code != 0:
            return None
        counted = [found.groups() for found in _NUMSTAT.finditer(ran.output)]
        return {
            "added": sum(int(added) for added, _ in counted if added != "-"),
            "removed": sum(int(removed) for _, removed in counted if removed != "-"),
            "files": len(counted),
        }

    async def diff(self, request: CodingJobRequest) -> CodingDiff:
        record = self.owned(request)
        if not _prepared(record):
            return CodingDiff(job_id=request.job_id)
        since = record["before"] or _EMPTY_TREE
        directory = shlex.quote(record["directory"])
        stat_cmd = (
            f"cd {directory} && git {_READ_ONLY_GIT}"
            f" diff --numstat --no-ext-diff --no-textconv {since}"
        )
        stat_run = await self._terminal.run(
            record["session_id"],
            stat_cmd,
            60,
            record["task_id"],
            folder=record["folder"],
            coding_job=True,
        )
        if stat_run.exit_code != 0:
            return CodingDiff(job_id=request.job_id)
        files = [
            CodingDiffFile(
                path=path,
                added=0 if added == "-" else int(added),
                removed=0 if removed == "-" else int(removed),
                binary=added == "-" or removed == "-",
            )
            for added, removed, path in (
                found.groups() for found in _NUMSTAT_FILE.finditer(stat_run.output)
            )
        ]
        if not files:
            return CodingDiff(job_id=request.job_id)
        patch_run = await self._terminal.run(
            record["session_id"],
            f"cd {directory} && git {_READ_ONLY_GIT} diff --no-ext-diff --no-textconv {since}",
            60,
            record["task_id"],
            folder=record["folder"],
            coding_job=True,
        )
        raw = self._hiding(request.job_id, patch_run.output) if patch_run.exit_code == 0 else ""
        truncated = len(raw) > MAX_PATCH_CHARS
        return CodingDiff(
            job_id=request.job_id,
            files=files,
            patch=raw[:MAX_PATCH_CHARS] if truncated else raw,
            truncated=truncated,
        )

    def _artifacts(self, record: dict[str, Any], named: list[str] | None) -> list[dict[str, Any]]:
        files = self._workspaces.files(record["task_id"], record["folder"])
        found: list[dict[str, Any]] = []
        for saved in artifacts(self._workspaces.home(), Path(record["directory"]), named):
            try:
                digest = files.artifact(saved.path).digest
            except (FileRefusal, NoSuchFile, Conflict):
                continue
            found.append(
                {"path": saved.path, "digest": digest, "kind": saved.kind, "bytes": saved.bytes}
            )
        return found

    def _directory(self, request: CodingJobStart) -> Path:
        refused = NoSuchFile(f"{request.directory} isn't a repository in the home folder.")
        if request.folder is None:
            raise refused
        found = self._workspaces.files(request.task_id, request.folder).in_home(request.directory)
        home = self._workspaces.home().resolve()
        if found is None:
            raise refused
        folder = home.joinpath(*found[0])
        if not folder.resolve().is_relative_to(home) or not (folder / ".git").exists():
            raise refused
        return folder

    def _path(self, job_id: str) -> Path:
        return self._records / (hashlib.sha256(job_id.encode()).hexdigest() + ".json")

    def _transcript_path(self, job_id: str) -> Path:
        return self._path(job_id).with_suffix(".transcript.json")


def answer(record: dict[str, Any]) -> CodingJob:
    return CodingJob(
        job_id=record["job_id"],
        state=record["state"],
        branch=record["branch"],
        commits=[Commit(**each) for each in record["commits"]],
        summary=record["summary"],
        error=record["error"],
        started_at=record["started_at"],
        ended_at=record["ended_at"],
        work=CodingWork(**record["work"]) if record.get("work") else None,
        changes=CodingChanges(**record["changes"]) if record.get("changes") else None,
        artifacts=[
            CodingArtifact(**each) for each in cast(list[Any], record.get("artifacts") or [])
        ],
        transcript=record.get("transcript"),
        trouble=record.get("trouble"),
    )


def said(message: dict[str, Any]) -> str:
    return "\n".join(
        str(part.get("text", "")) for part in message.get("parts", []) if part.get("type") == "text"
    ).strip()


def entries(messages: list[dict[str, Any]], repository: str) -> tuple[list[TranscriptEntry], bool]:
    """The transcript's newest entries, and whether older ones were left out; each step titled by
    what it acted on (`target`), the job's `repository` paths written from it."""
    found = [
        TranscriptEntry(
            role="user" if message.get("info", {}).get("role") == "user" else "assistant",
            text=said(message)[:MOST_WORDS],
            tools=[
                ToolStep(
                    tool=str(part.get("tool", "")),
                    status=str(part.get("state", {}).get("status", "")),
                    title=target(part.get("state", {}), repository),
                    output=step_output(part.get("state", {}), repository),
                )
                for part in message.get("parts", [])
                if part.get("type") == "tool"
            ],
        )
        for message in messages
    ]
    return found[-MOST_ENTRIES:], len(found) > MOST_ENTRIES


# A step's inputs that say what it acted on, most telling first, in every coding agent's names.
_TARGETS = (
    "command",
    "file_path",
    "filePath",
    "notebook_path",
    "pattern",
    "path",
    "url",
    "query",
    "id",
    "name",
    "description",
)


def _within_repository(said: str, repository: str) -> str:
    root = repository.rstrip("/")
    within = said.replace(f"{root}/", "") if root else said
    return re.sub(re.escape(root) + r"(?![\w.-])", ".", within) if root else within


def target(state: dict[str, Any], repository: str) -> str:
    """What a step acted on, from its own input (the command, the file), else the title its
    coding agent's reader gave it; a path in the job's repository written from there."""
    given = state.get("input")
    inputs = cast(dict[str, Any], given) if isinstance(given, dict) else {}
    found = next((str(inputs[key]) for key in _TARGETS if inputs.get(key)), None)
    said = found if found is not None else str(state.get("title") or "")
    return _within_repository(said, repository)[:500]


def step_output(state: dict[str, Any], repository: str) -> str | None:
    """Bounded command or tool output captured on `state`, if any."""
    raw = state.get("output") or state.get("error")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return _within_repository(raw.strip(), repository)[:MOST_OUTPUT]


def _write(file: Path, value: object) -> None:
    file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = file.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, "w") as out:
        out.write(json.dumps(value))
    temporary.replace(file)


def _prepared(record: dict[str, Any]) -> bool:
    return bool(record.get("prepared", True))


def _hidden_in(said: object, values: set[str]) -> object:
    if not values:
        return said
    if isinstance(said, str):
        return command_secrets.hidden(said, values)
    if isinstance(said, list):
        return [_hidden_in(each, values) for each in cast(list[object], said)]
    if isinstance(said, dict):
        return {
            key: _hidden_in(each, values) for key, each in cast(dict[str, object], said).items()
        }
    return said


def _owner(record: dict[str, Any]) -> dict[str, Any]:
    return {key: record.get(key) for key in ("session_id", "trigger", "task_id")}


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
