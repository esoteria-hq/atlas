"""Coding job cards over the socket: `coding_job.list`, the `coding_job.card`
event, published to the chat that launched the job and each chat watching it whenever how it
stands changes (`store.coding_jobs.show_changes_with`: its launch, a read of its receipt, its end,
the user's Stop, its pull request moving on GitHub), `coding_job.stop`, the card's Stop, and
`coding_job.work`, the card's Open: the job's own work as it goes, read where it runs (the cloud
computer's `/coding/transcript`, or `coding.transcript` from the job's Mac). A card shows under
any message that lists its job (SendToUser `coding_jobs`), never by itself. A Stop cancels that
job as Atlas's own cancel does, on the cloud computer or the user's Mac, needing no card: it is
the user's own press on Atlas's own work. An end it brings as stopped wakes no run:
the card shows the user what they did
(`coding_jobs.stopped_on_its_card`). The chat's Stop (`session.interrupt`) drops every job the
chat launched that hasn't ended, telling no run (`stop_the_chats`), each then stopped where it
runs (`coding_job_stops`)."""

from __future__ import annotations

import contextlib
import re
import sqlite3
from collections.abc import Callable
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any, cast

from atlas import files_computer
from atlas.api import coding_job_notices, coding_job_paths, mac_coding_jobs
from atlas.api.contracts.coding_jobs import (
    CodingJobArtifact,
    CodingJobArtifactKind,
    CodingJobCard,
    CodingJobCardPayload,
    CodingJobChanges,
    CodingJobComputer,
    CodingJobEntry,
    CodingJobListParams,
    CodingJobListResult,
    CodingJobProgressPayload,
    CodingJobPullRequest,
    CodingJobPullRequestState,
    CodingJobState,
    CodingJobStep,
    CodingJobStopParams,
    CodingJobStopResult,
    CodingJobWorkParams,
    CodingJobWorkResult,
    CodingPendingPermission,
)
from atlas.api.contracts.mac_coding_jobs import (
    CodingProgressOnTheMac,
    CodingTranscriptEntry,
    CodingTranscriptParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.coding_agent_kinds import MAC
from atlas.coding_job_results import Artifact, user_error
from atlas.config_coding_agents import agent_display_name
from atlas.connections.reach import Using
from atlas.devices.devices import NotAnswered, Refused
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.cloud_computer_types import Asker
from atlas.integrations.coding_agents import driver
from atlas.integrations.errors import ProviderError
from atlas.store import (
    coding_job_repositories,
    coding_jobs,
    devices,
    mac_pull_request_reads,
    published_files,
    tasks,
)
from atlas.store.coding_jobs import Job

if TYPE_CHECKING:
    from atlas.api.live_sessions import LiveSessions
    from atlas.api.ws import RpcConnection

_UNDER_WAY = frozenset({"waiting", "starting", "working"})
_REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
NEW_PROJECT = "New project"
_ATLAS_BRANCH = re.compile(r"^atlas/job-[0-9a-f]+$")
_SHOWN_KINDS: dict[str, CodingJobArtifactKind] = {"image": "image", "video": "video"}
_STEPS_ON_THE_MAC = (
    "Atlas can't reach your {computer} to read its steps right now; they stay in the job's folder"
    " there."
)
_STEPS_OUT_OF_REACH = "Atlas can't reach the cloud computer to read its steps right now."
_READ_S = 10
_pending_permissions: dict[str, CodingPendingPermission] = {}


def _pending_permission_of(job_id: str) -> CodingPendingPermission | None:
    """Latest pending interactive permission prompt cached for `job_id`, if any."""
    return _pending_permissions.get(job_id)


def clear_pending_permission(job_id: str) -> None:
    """Clear any cached pending interactive permission prompt for `job_id`."""
    _pending_permissions.pop(job_id, None)


def view(session_id: str, job: Job, database: sqlite3.Connection) -> CodingJobCard:
    """The job's card in the chat `session_id`."""
    result = job.result
    branch = (result.branch if result else None) or job.work_branch
    counts = job.counts
    return CodingJobCard(
        id=job.job_id,
        session_id=session_id,
        title=job.title,
        agent=agent_display_name(job.agent),
        where=job.place,
        computer=_computer(database, job),
        project=_project(job),
        state=cast(CodingJobState, job.state),
        branch=None if branch is None or _ATLAS_BRANCH.match(branch) else branch,
        changes=CodingJobChanges(added=counts.added, removed=counts.removed, files=counts.files)
        if counts
        else None,
        pull_request=_pull_request(database, job),
        artifacts=[_artifact(database, job, each) for each in result.artifacts] if result else [],
        error=_error_line(job),
        started_at=job.started_at,
    )


def _error_line(job: Job) -> str | None:
    if job.state != "failed" or job.result is None or not job.result.error:
        return None
    cleaned = " ".join(_from_its_repository(user_error(job.result.error), job).split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= 240 else cleaned[:237] + "..."


def _computer(database: sqlite3.Connection, job: Job) -> CodingJobComputer | None:
    """The user's computer the job runs on, by its platform: a Mac, else a computer. One
    forgotten since goes by the computers that take coding jobs now."""
    if job.place != MAC:
        return None
    platform = devices.platform_of(database, job.device_id) if job.device_id else None
    if platform is None:
        return "Mac" if files_computer.coding_computer() == "Mac" else "computer"
    return "Mac" if platform == "macos" else "computer"


def _project(job: Job) -> str:
    return job.repo if job.folder is not None or _REPOSITORY.match(job.repo) else NEW_PROJECT


def _pull_request(database: sqlite3.Connection, job: Job) -> CodingJobPullRequest | None:
    """Its pull request and that request's state as GitHub last told it (or the user's Mac last
    read it), else as it opened."""
    url = job.result.pr_url if job.result else None
    if url is None:
        return None
    kept = coding_job_repositories.find(database, job.job_id)
    read = mac_pull_request_reads.state_of(database, job.job_id) if kept is None else None
    state = (kept.pr_state if kept else read) or ("draft" if kept and kept.draft else "open")
    return CodingJobPullRequest(url=url, state=cast(CodingJobPullRequestState, state))


def _artifact(database: sqlite3.Connection, job: Job, each: Artifact) -> CodingJobArtifact:
    session = _session_of(database, job) if job.place != MAC else None
    copy = published_files.newest_from(database, session, each.path) if session else None
    return CodingJobArtifact(
        name=PurePosixPath(each.path).name,
        kind=_SHOWN_KINDS.get(each.kind, "file"),
        bytes=each.bytes or (copy.size if copy else 0),
        path=each.path,
        file_id=copy.id if copy else None,
    )


def _chats_of(database: sqlite3.Connection, job: Job) -> list[str]:
    launched = _session_of(database, job)
    chats = [launched] if launched else []
    chats += [each for each in coding_jobs.watchers(database, job.job_id) if each not in chats]
    return chats


def _publish_progress(
    sessions: LiveSessions,
    database: sqlite3.Connection,
    job: Job,
    progress: CodingProgressOnTheMac,
) -> None:
    """Cache latest `pending_permission` and publish live `coding_job.progress` to the launching
    and watching chats."""
    if progress.pending_permission is not None:
        _pending_permissions[job.job_id] = progress.pending_permission
    else:
        _pending_permissions.pop(job.job_id, None)
    entries = [_entry_from_mac(each, job) for each in progress.entries]
    changes = (
        CodingJobChanges(
            added=progress.changes.added,
            removed=progress.changes.removed,
            files=progress.changes.files,
        )
        if progress.changes is not None
        else None
    )
    for session_id in _chats_of(database, job):
        sessions.publish(
            session_id,
            CodingJobProgressPayload(
                job_id=job.job_id,
                session_id=session_id,
                entries=entries,
                cut=progress.cut,
                changes=changes,
                pending_permission=progress.pending_permission,
            ),
        )


def progress_publisher(
    sessions: LiveSessions,
) -> Callable[[sqlite3.Connection, Job, CodingProgressOnTheMac], None]:
    """Bind `_publish_progress` to `sessions` for `mac_coding_jobs.progress_with`."""

    def publish(database: sqlite3.Connection, job: Job, progress: CodingProgressOnTheMac) -> None:
        _publish_progress(sessions, database, job, progress)

    return publish


def publishing(sessions: LiveSessions) -> None:
    """Have every change to how a job stands reach the clients of its chat and of each chat
    watching it as `coding_job.card`."""

    def published(database: sqlite3.Connection, job: Job) -> None:
        if job.ended or job.state not in _UNDER_WAY:
            clear_pending_permission(job.job_id)
        for session_id in _chats_of(database, job):
            card = view(session_id, job, database)
            sessions.publish(session_id, CodingJobCardPayload(card=card))

    coding_jobs.show_changes_with(published)


def stop_publishing() -> None:
    """The sessions are closing: a job's change reaches no chat's clients."""
    _pending_permissions.clear()
    coding_jobs.show_changes_with(None)


async def listing(connection: RpcConnection, params: CodingJobListParams) -> CodingJobListResult:
    database = connection.database
    if params.session_id is not None:
        jobs = coding_jobs.in_the_chat(database, params.session_id)
        return CodingJobListResult(cards=[view(params.session_id, job, database) for job in jobs])
    jobs = coding_jobs.all_recent(database, limit=params.limit)
    return CodingJobListResult(
        cards=[view(_session_of(database, job) or "", job, database) for job in jobs]
    )


async def stop(connection: RpcConnection, params: CodingJobStopParams) -> CodingJobStopResult:
    database = connection.database
    job = coding_jobs.find(database, params.job_id)
    task = tasks.find(database, job.task_id) if job else None
    if job is None or task is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "There's no such coding job.")
    now = connection.accounts.clock().timestamp()
    clear_pending_permission(job.job_id)
    if job.state in _UNDER_WAY:
        coding_jobs.stopped_on_its_card(database, job.job_id, now=now)
    if job.state in _UNDER_WAY and job.place == MAC:
        problem = await mac_coding_jobs.stop(database, connection.devices, job, now)
        if problem is not None:
            raise RpcError(RpcErrorCode.UNAVAILABLE, problem)
    elif job.state in _UNDER_WAY:
        try:
            await _cancel_on_the_cloud_computer(connection, job)
        except CloudComputerError as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    stood = coding_jobs.find(database, params.job_id)
    assert stood is not None
    return CodingJobStopResult(card=view(task.session_id, stood, database))


async def work(connection: RpcConnection, params: CodingJobWorkParams) -> CodingJobWorkResult:
    """The job's own work as it stands: its card, its conversation and steps as the coding agent
    keeps them (read from the cloud computer without claiming its task, or from the job's Mac),
    its summary and commits."""
    database = connection.database
    job = coding_jobs.find(database, params.job_id)
    task = tasks.find(database, job.task_id) if job else None
    if job is None or task is None or job.deleted_at is not None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "There's no such coding job.")
    result = job.result
    summary = (
        (result.summary or (user_error(result.error) if result.error else None)) if result else None
    )
    said = CodingJobWorkResult(
        card=view(task.session_id, job, database),
        entries=[],
        summary=_from_its_repository(summary, job) if summary else None,
        commits=[subject for _, subject in result.commits] if result else [],
        pending_permission=_pending_permission_of(job.job_id),
    )
    transcript = await (
        _transcript_on_the_mac(connection, job)
        if job.place == MAC
        else _transcript_on_the_cloud_computer(connection, job)
    )
    if isinstance(transcript, str):
        return said.model_copy(update={"unavailable": transcript})
    entries = cast(list[dict[str, Any]], transcript.get("entries") or [])
    raw_diff = transcript.get("diff")
    diff = (
        _from_its_repository(raw_diff, job)
        if isinstance(raw_diff, str) and raw_diff.strip()
        else None
    )
    return said.model_copy(
        update={
            "entries": [_entry(each, job) for each in entries if each.get("role") in _ROLES],
            "cut": bool(transcript.get("cut")),
            "diff": diff,
        }
    )


_ROLES = ("user", "assistant")


async def _transcript_on_the_mac(connection: RpcConnection, job: Job) -> dict[str, Any] | str:
    try:
        answered = await connection.devices.ask(
            mac_coding_jobs.COMMANDS,
            "coding.transcript",
            CodingTranscriptParams(job_id=job.job_id).model_dump(),
            within_s=_READ_S,
            device_id=job.device_id,
            changes=False,
        )
    except (Refused, NotAnswered):
        return _STEPS_ON_THE_MAC.format(computer=_computer(connection.database, job))
    return answered.result


async def _transcript_on_the_cloud_computer(
    connection: RpcConnection, job: Job
) -> dict[str, Any] | str:
    computer = whole_cloud_computer(connection.accounts.cloud_computer)
    agent = driver(job.agent, computer) if computer is not None else None
    runs_as = tasks.find(connection.database, job.runs_as)
    if agent is None or runs_as is None:
        return _STEPS_OUT_OF_REACH
    asker = Asker(runs_as.session_id, runs_as.trigger, runs_as.id, runs_as.epoch)
    try:
        return await agent.transcript(job.job_id, asker)
    except CloudComputerError:
        return _STEPS_OUT_OF_REACH


def _entry_from_mac(said: CodingTranscriptEntry, job: Job) -> CodingJobEntry:
    return CodingJobEntry(
        role=said.role,
        text=_from_its_repository(said.text, job),
        steps=[
            CodingJobStep(
                tool=each.tool,
                status=each.status,
                title=_from_its_repository(each.title, job),
                output=_step_output(each.output, job),
            )
            for each in said.tools
        ],
    )


def _entry(said: dict[str, Any], job: Job) -> CodingJobEntry:
    tools = cast(list[dict[str, Any]], said.get("tools") or [])
    return CodingJobEntry(
        role=said["role"],
        text=_from_its_repository(str(said.get("text") or ""), job),
        steps=[
            CodingJobStep(
                tool=str(each.get("tool") or ""),
                status=str(each.get("status") or ""),
                title=_from_its_repository(str(each.get("title") or ""), job),
                output=_step_output(each.get("output"), job),
            )
            for each in tools
        ],
    )


def _step_output(raw: object, job: Job) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    return _from_its_repository(raw.strip(), job)


def _from_its_repository(words: str, job: Job) -> str:
    return coding_job_paths.as_the_user_reads(words, job.job_id, job.place)


def stop_the_chats(connection: RpcConnection, session_id: str) -> bool:
    """The chat's Stop reaches every coding job the chat launched that hasn't ended, wherever it
    runs, its launching turn completed or not (one the user allowed on its card ran under a turn
    that had already answered): each is
    dropped (`coding_jobs.stop_unfinished_in`: nothing told, so its end wakes no one), its Stop
    owed where it runs (`coding_job_stops`). Whether any job was stopped."""
    now = connection.accounts.clock().timestamp()
    stopped = coding_jobs.stop_unfinished_in(connection.database, session_id, now=now)
    for job in stopped:
        clear_pending_permission(job.job_id)
    return bool(stopped)


async def _cancel_on_the_cloud_computer(connection: RpcConnection, job: Job) -> None:
    computer = whole_cloud_computer(connection.accounts.cloud_computer)
    agent = driver(job.agent, computer) if computer is not None else None
    task = tasks.find(connection.database, job.runs_as)
    if agent is None or task is None:
        raise CloudComputerError("Atlas can't reach that coding job now.")
    asker = Asker(task.session_id, task.trigger, task.id, task.epoch)
    receipt = await agent.cancel(job.job_id, asker)
    accounts = connection.accounts
    using = Using(connection.database, accounts.providers, accounts.clock)
    now = accounts.clock().timestamp()
    with contextlib.suppress(ProviderError, CloudComputerError):
        await coding_job_notices.kept(
            connection.database, agent, job.job_id, receipt, asker, using, now=now
        )


def _session_of(database: sqlite3.Connection, job: Job) -> str | None:
    task = tasks.find(database, job.task_id)
    return task.session_id if task else None


CODING_JOB_ANSWERS = (
    rpc(
        "coding_job.list",
        listing,
        (
            "The coding jobs the chat launched or watches, oldest first, each as its card,"
            " which shows under any message listing the job: the coding agent, where it runs,"
            " how it stands, the Repository, its branch, change counts, pull request and its"
            " state, and the files it saved."
        ),
    ),
    rpc(
        "coding_job.stop",
        stop,
        (
            "The user's Stop on a coding job card: the job is cancelled, and the run that"
            " launched it is told it ended. A job that already ended answers its card as it"
            " stands."
        ),
    ),
    rpc(
        "coding_job.work",
        work,
        (
            "A coding job's own work as it stands, for its view (the card's Open): its card,"
            " its conversation and the steps the coding agent took, its summary and commits."
            " Reading it asks nothing of the job. Refused (-32602) for a job that doesn't exist"
            " or was deleted."
        ),
    ),
)
