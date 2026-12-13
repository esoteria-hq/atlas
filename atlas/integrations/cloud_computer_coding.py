"""Coding jobs on the cloud computer as the engine drives them (`/coding/...`, the service's
`coding_jobs.py`): Atlas's coding agent started in a repository in the home folder, pointed at the
model relay with the job's token, and its receipt, transcript, follow-ups and cancel. A receipt
stays readable after the job ends and after its task stopped, read without claiming the task."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal, Protocol, cast

import httpx

from atlas.integrations.cloud_computer_answers import action_answer, response_object
from atlas.integrations.cloud_computer_types import Asker

type CodingJobState = Literal[
    "waiting", "starting", "working", "done", "failed", "stopped", "unknown"
]
# How a follow-up reaches a working job: after its current reply, at its next step, or after
# stopping its turn.
type ReplyMode = Literal["queue", "steer", "interrupt"]
type Post = Callable[[str, Asker, dict[str, Any]], Awaitable[dict[str, Any]]]
type ReadAwake = Callable[[str, dict[str, Any]], Awaitable[httpx.Response]]


class Send(Protocol):
    """The transport's own request, claiming no task, waking the machine if it sleeps."""

    async def __call__(
        self, path: str, body: dict[str, Any], *, session_id: str | None = None
    ) -> httpx.Response: ...


@dataclass(frozen=True)
class TakenFrom:
    """The task a job belongs to when a later task takes over a job that ended, and its session:
    the same chat's, or, for a routine's next run, an earlier run's of that routine."""

    task_id: str
    session_id: str


type ModelWire = Literal["responses", "messages"]


@dataclass(frozen=True)
class ModelRelay:
    """The relay's base address the coding agent is given (`atlas.model_relay_route.address`),
    the job's token (`store.coding_job_tokens`), and the API wire it speaks."""

    base_url: str
    token: str
    wire: ModelWire = "responses"

    def fields(self) -> dict[str, str]:
        sent = {"base_url": self.base_url, "token": self.token}
        return {**sent, "wire": self.wire} if self.wire != "responses" else sent


@dataclass(frozen=True)
class CodingWork:
    """The job's Work branch as it ended: a bundle of it since the start, kept on the cloud
    computer at `path` (pinned by its SHA-256, `digest`), and the branch's commit (`tip`)."""

    path: str
    digest: str
    tip: str


@dataclass(frozen=True)
class CodingArtifact:
    """A screenshot or recording the job's coding agent saved (every one so far while it works,
    those its summary names once it ended), kept on the cloud computer at `path` (pinned by its
    SHA-256, `digest`): an image or a video, of `bytes`."""

    path: str
    digest: str
    kind: str = "image"
    bytes: int = 0


@dataclass(frozen=True)
class CodingChanges:
    """What the job changed since it started, as git counts it: lines added and removed, and
    files changed."""

    added: int
    removed: int
    files: int


@dataclass(frozen=True)
class CodingJobReceipt:
    """How the job stands: its state, its branch and the commits there since it started (sha and
    subject, oldest first), the coding agent's summary, why it failed, its Work branch's work
    once it ended with commits there, the screenshots and recordings it saved, its change counts,
    and where its full transcript was written when it ended."""

    job_id: str
    state: CodingJobState
    branch: str | None
    commits: tuple[tuple[str, str], ...]
    summary: str
    error: str | None
    started_at: float
    ended_at: float | None
    work: CodingWork | None = None
    transcript: str | None = None
    artifacts: tuple[CodingArtifact, ...] = ()
    # Why the user's own coding agent couldn't work: not_installed, not_signed_in or bad_key.
    trouble: str | None = None
    changes: CodingChanges | None = None


@dataclass(frozen=True)
class Attachments:
    """What a launch or a follow-up hands the coding agent: home folder paths on the cloud
    computer of `images` it is shown and `files` saved for it in its repository's `uploads/`."""

    images: tuple[str, ...] = ()
    files: tuple[str, ...] = ()

    def fields(self) -> dict[str, Any]:
        return {"images": list(self.images), "files": list(self.files)}


NOTHING_ATTACHED = Attachments()


@dataclass(frozen=True)
class CodingDump:
    """The job's full transcript as the cloud computer wrote it: its path there and its size."""

    path: str
    bytes: int


class CodingJobs:
    """The cloud computer's coding jobs through its authenticated transport: `post` claims the
    asking task's turn, `read_awake` reads only while the machine is awake and claims nothing,
    `send` asks claiming nothing."""

    def __init__(self, post: Post, read_awake: ReadAwake, send: Send) -> None:
        self._post = post
        self._read_awake = read_awake
        self._send = send

    async def start(
        self,
        job_id: str,
        *,
        directory: str,
        prompt: str,
        relay: ModelRelay,
        asker: Asker,
        brief: str = "",
        work_branch: str | None = None,
        attachments: Attachments = NOTHING_ATTACHED,
        secrets: dict[str, str] | None = None,
    ) -> CodingJobReceipt:
        """Start the job, answering at once, the user's `secrets` the launch named set for its
        commands; starting it again with the same prompt answers its receipt, never a second job.
        CloudComputerError saying why when an attachment breaks a limit, nothing started."""
        body: dict[str, Any] = {
            "job_id": job_id,
            "directory": directory,
            "prompt": prompt,
            "brief": brief,
            "work_branch": work_branch,
            "model_relay": relay.fields(),
            **attachments.fields(),
        }
        if secrets:
            body["secrets"] = secrets
        return _receipt(await self._post("/coding/start", asker, body))

    async def start_own(
        self,
        job_id: str,
        *,
        agent: str,
        directory: str,
        prompt: str,
        secrets: dict[str, str],
        asker: Asker,
        brief: str = "",
        work_branch: str | None = None,
        attachments: Attachments = NOTHING_ATTACHED,
        model: str | None = None,
        harness: dict[str, Any] | None = None,
        relay: ModelRelay | None = None,
    ) -> CodingJobReceipt:
        """Start the job with a non-Atlas coding agent (`pi`, `claude_code`, `codex`, or `acp`),
        its model calls its provider's under the user's own sign-in or key: a key among `secrets`
        (their command secrets), which the machine keeps nowhere, on `model` when the user asked
        for one; as `start` otherwise."""
        body: dict[str, Any] = {
            "job_id": job_id,
            "agent": agent,
            "directory": directory,
            "prompt": prompt,
            "brief": brief,
            "work_branch": work_branch,
            "secrets": secrets,
            **attachments.fields(),
        }
        if model:
            body["model"] = model
        if harness is not None:
            body["harness"] = harness
        if relay is not None:
            body["model_relay"] = relay.fields()
        return _receipt(await self._post("/coding/start", asker, body))

    async def sign_in(self, agent: str, command_id: str, asker: Asker) -> dict[str, Any]:
        """Start the device sign-in of the user's `agent` (codex) as the asking task's command
        `command_id`: its receipt so far, read later as any command's (`command_status`)."""
        body = {"agent": agent, "command_id": command_id}
        return await self._post("/coding/sign-in", asker, body)

    async def status(self, job_id: str, asker: Asker) -> CodingJobReceipt:
        return _receipt(await self._post("/coding/status", asker, {"job_id": job_id}))

    async def status_if_awake(self, job_id: str, asker: Asker) -> CodingJobReceipt:
        """`status` without claiming the asking task, so a stopped task's job reads too, and only
        while the cloud computer is awake: CloudComputerError while it sleeps, never a wake."""
        response = await self._read_awake(
            "/coding/status", {"job_id": job_id, **asker.identity_fields()}
        )
        return _receipt(action_answer("/coding/status", response, response_object(response)))

    async def work_if_awake(
        self, job_id: str, work: CodingWork | CodingArtifact, asker: Asker
    ) -> bytes:
        """The job's bundle or artifact `work` names, read as the job's own file: its owner
        `asker` checked, never its task's lease (which has moved on by the job's end), only while
        the cloud computer is awake, refused when it changed since the end. CloudComputerError
        when it can't be read."""
        named = {
            "job_id": job_id,
            "path": work.path,
            "expected_digest": work.digest,
            **asker.identity_fields(),
        }
        response = await self._read_awake("/coding/file", named)
        if not response.is_success:
            action_answer("/coding/file", response, response_object(response))
        return response.content

    async def transcript(self, job_id: str, asker: Asker) -> dict[str, Any]:
        """The job's transcript as the service answers it (`CodingTranscript`), `asker` being the
        task it belongs to, read without claiming that task (the user opening the job's work,
        while it runs or after its task ended); the machine is woken if it sleeps."""
        response = await self._send(
            "/coding/transcript",
            {"job_id": job_id, **asker.identity_fields()},
            session_id=asker.session_id,
        )
        return action_answer("/coding/transcript", response, response_object(response))

    async def diff(self, job_id: str, asker: Asker) -> dict[str, Any]:
        """The job's changed files and bounded unified diff (`CodingDiff`), read without claiming
        its task."""
        response = await self._send(
            "/coding/diff",
            {"job_id": job_id, **asker.identity_fields()},
            session_id=asker.session_id,
        )
        return action_answer("/coding/diff", response, response_object(response))

    async def reply(
        self,
        job_id: str,
        text: str,
        asker: Asker,
        *,
        mode: ReplyMode = "queue",
        relay: ModelRelay | None = None,
        attachments: Attachments = NOTHING_ATTACHED,
        taken_from: TakenFrom | None = None,
        secrets: dict[str, str] | None = None,
    ) -> CodingJobReceipt:
        """Follow the job up as `mode` says: after its current reply, at its next step, or after
        stopping its turn; a job that has ended works again, given the relay with a live token.
        `taken_from` names the task
        the job belongs to when `asker`, a later task of its chat or its routine's next run, takes
        over a job that ended; its session is sent only when it isn't the asker's.
        The user's Claude Code is given their `secrets` again, its key among them."""
        body: dict[str, Any] = {
            "job_id": job_id,
            "text": text,
            "mode": mode,
            **attachments.fields(),
        }
        if relay is not None:
            body["model_relay"] = relay.fields()
        if taken_from is not None:
            body["from_task_id"] = taken_from.task_id
            if taken_from.session_id != asker.session_id:
                body["from_session_id"] = taken_from.session_id
        if secrets:
            body["secrets"] = secrets
        return _receipt(await self._post("/coding/reply", asker, body))

    async def dump(self, job_id: str, asker: Asker) -> CodingDump:
        """Write the job's full transcript as it stands to a file on the cloud computer."""
        answer = await self._post("/coding/dump", asker, {"job_id": job_id})
        return CodingDump(str(answer["path"]), int(answer["bytes"]))

    async def cancel(self, job_id: str, asker: Asker) -> CodingJobReceipt:
        """End the job, `asker` being the task it belongs to, stopped or not, without claiming
        that task; the machine is woken if it sleeps."""
        response = await self._send(
            "/coding/cancel",
            {"job_id": job_id, **asker.identity_fields()},
            session_id=asker.session_id,
        )
        return _receipt(action_answer("/coding/cancel", response, response_object(response)))

    async def cancel_if_awake(self, job_id: str, asker: Asker) -> CodingJobReceipt | None:
        """`cancel`, only while the cloud computer is awake (CloudComputerError while it sleeps,
        never a wake); None when it has no such job, as when a start never landed."""
        response = await self._read_awake(
            "/coding/cancel", {"job_id": job_id, **asker.identity_fields()}
        )
        if response.status_code == 404:
            return None
        return _receipt(action_answer("/coding/cancel", response, response_object(response)))


def _receipt(answer: dict[str, Any]) -> CodingJobReceipt:
    commits = cast(list[dict[str, str]], answer.get("commits") or [])
    work = cast(dict[str, str] | None, answer.get("work"))
    artifacts = cast(list[dict[str, Any]], answer.get("artifacts") or [])
    changes = cast(dict[str, int] | None, answer.get("changes"))
    return CodingJobReceipt(
        job_id=str(answer["job_id"]),
        state=cast(CodingJobState, answer["state"]),
        branch=answer.get("branch"),
        commits=tuple((each["sha"], each["subject"]) for each in commits),
        summary=str(answer.get("summary") or ""),
        error=answer.get("error"),
        started_at=float(answer["started_at"]),
        ended_at=None if answer.get("ended_at") is None else float(answer["ended_at"]),
        work=CodingWork(work["path"], work["digest"], work["tip"]) if work else None,
        transcript=answer.get("transcript"),
        artifacts=tuple(
            CodingArtifact(
                str(each["path"]),
                str(each["digest"]),
                str(each.get("kind") or "image"),
                int(each.get("bytes") or 0),
            )
            for each in artifacts
        ),
        trouble=answer.get("trouble"),
        changes=CodingChanges(changes["added"], changes["removed"], changes["files"])
        if changes
        else None,
    )
