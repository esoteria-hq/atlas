"""Direct coding job card/side-pane actions over /ws: `coding_job.diff`, `coding_job.reply`, and
`coding_job.open_folder`."""

from __future__ import annotations

import contextlib
import sqlite3
from typing import TYPE_CHECKING, Any, cast

from atlas import config, model_relay_route
from atlas.api import (
    coding_direct_launch,
    coding_job_cards,
    coding_job_notices,
    coding_job_paths,
    mac_coding_jobs,
)
from atlas.api.contracts.coding_jobs import (
    CodingJobDiffParams,
    CodingJobDiffResult,
    CodingJobFileChange,
    CodingJobOpenFolderParams,
    CodingJobOpenFolderResult,
    CodingJobReplyParams,
    CodingJobReplyResult,
)
from atlas.api.contracts.mac_coding_jobs import CodingDiffParams, CodingOpenFolderParams
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.coding_agent_kinds import LONGEST_JOB, MAC, requires_relay, wants_relay
from atlas.coding_job_results import ENDED
from atlas.connections.reach import Using
from atlas.devices.devices import NotAnswered, Refused
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_coding import ModelRelay
from atlas.integrations.cloud_computer_config import whole_cloud_computer
from atlas.integrations.cloud_computer_types import Asker
from atlas.integrations.coding_agents import FollowUp, driver, model_relay_address, relay_wire_of
from atlas.integrations.errors import ProviderError
from atlas.store import cloud_secrets, coding_job_tokens, coding_jobs, tasks
from atlas.store.coding_jobs import Job
from atlas.store.vault import VaultUnavailable

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_READ_S = 15
_REPLY_S = 60
_READ_ALLOWANCE = 600
_DIFF_UNAVAILABLE_MAC = "Atlas can't reach your computer to read this job's diff right now."
_DIFF_UNAVAILABLE_CLOUD = "Atlas can't reach the cloud computer to read this job's diff right now."


def _find_job_and_task(database: sqlite3.Connection, job_id: str) -> tuple[Job, tasks.Task]:
    job = coding_jobs.find(database, job_id)
    task = tasks.find(database, job.task_id) if job else None
    if job is None or task is None or job.deleted_at is not None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "There's no such coding job.")
    return job, task


def _saved_secrets(database: sqlite3.Connection, names: tuple[str, ...]) -> dict[str, str]:
    if not names:
        return {}
    try:
        available = cloud_secrets.environment(database)
    except VaultUnavailable:
        return {}
    return {name: available[name] for name in names if name in available}


def _clean_diff(raw: dict[str, Any], job: Job) -> CodingJobDiffResult:
    files_raw = cast(list[dict[str, Any]], raw.get("files") or [])
    files = [
        CodingJobFileChange(
            path=coding_job_paths.as_the_user_reads(
                str(each.get("path") or ""), job.job_id, job.place
            ),
            added=int(each.get("added") or 0),
            removed=int(each.get("removed") or 0),
            binary=bool(each.get("binary")),
        )
        for each in files_raw
    ]
    patch = coding_job_paths.as_the_user_reads(str(raw.get("patch") or ""), job.job_id, job.place)
    return CodingJobDiffResult(files=files, patch=patch, truncated=bool(raw.get("truncated")))


async def diff(connection: RpcConnection, params: CodingJobDiffParams) -> CodingJobDiffResult:
    """Read changed files and bounded unified diff for `params.job_id` where the job runs."""
    job, _ = _find_job_and_task(connection.database, params.job_id)
    if job.place == MAC:
        try:
            answered = await connection.devices.ask(
                mac_coding_jobs.COMMANDS,
                "coding.diff",
                CodingDiffParams(job_id=job.job_id).model_dump(),
                within_s=_READ_S,
                device_id=job.device_id,
                changes=False,
            )
        except (Refused, NotAnswered):
            return CodingJobDiffResult(unavailable=_DIFF_UNAVAILABLE_MAC)
        return _clean_diff(answered.result, job)
    computer = whole_cloud_computer(connection.accounts.cloud_computer)
    agent = driver(job.agent, computer) if computer is not None else None
    runs_as = tasks.find(connection.database, job.runs_as)
    if agent is None or runs_as is None:
        return CodingJobDiffResult(unavailable=_DIFF_UNAVAILABLE_CLOUD)
    asker = Asker(runs_as.session_id, runs_as.trigger, runs_as.id, runs_as.epoch)
    try:
        raw = await agent.diff(job.job_id, asker)
    except CloudComputerError:
        return CodingJobDiffResult(unavailable=_DIFF_UNAVAILABLE_CLOUD)
    return _clean_diff(raw, job)


async def open_folder(
    connection: RpcConnection, params: CodingJobOpenFolderParams
) -> CodingJobOpenFolderResult:
    """Reveal a local coding job's repository folder on the user's computer."""
    job, _ = _find_job_and_task(connection.database, params.job_id)
    if job.place != MAC:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Only coding jobs running on your computer have a local folder to open.",
        )
    try:
        answered = await connection.devices.ask(
            mac_coding_jobs.COMMANDS,
            "coding.open_folder",
            CodingOpenFolderParams(job_id=job.job_id).model_dump(),
            within_s=_READ_S,
            device_id=job.device_id,
            changes=False,
        )
    except (Refused, NotAnswered) as error:
        raise RpcError(
            RpcErrorCode.UNAVAILABLE,
            "Atlas can't reach your computer to open that folder right now.",
        ) from error
    return CodingJobOpenFolderResult(opened=bool(answered.result.get("opened")))


async def _reply_on_mac(
    connection: RpcConnection,
    job: Job,
    task: tasks.Task,
    params: CodingJobReplyParams,
    now: float,
) -> CodingJobReplyResult:
    relay: dict[str, str] | None = None
    if wants_relay(job.agent, job.secret_names):
        wire = relay_wire_of(connection.accounts.coding_wire)
        if wire is None:
            if requires_relay(job.agent):
                raise RpcError(
                    RpcErrorCode.UNAVAILABLE, "Atlas's model relay isn't ready right now."
                )
        else:
            address = await model_relay_address() or model_relay_route.path(config.profile_name())
            token = coding_job_tokens.mint(
                connection.database, job_id=job.job_id, task_id=task.id, now=now
            )
            relay = {"base_url": address, "token": token, "wire": wire}
    mcp = await coding_direct_launch.mcp_bridge(connection, job.job_id, task.id, now)
    payload: dict[str, Any] = {
        "job_id": job.job_id,
        "prompt": params.text.strip(),
        "mode": params.mode,
        "relay": relay,
        "attachments": [],
        "secrets": _saved_secrets(connection.database, job.secret_names),
        "mcp": mcp.model_dump(),
    }
    try:
        answered = await connection.devices.ask(
            mac_coding_jobs.COMMANDS,
            "coding.reply",
            payload,
            within_s=_REPLY_S,
            device_id=job.device_id,
            changes=True,
        )
    except (Refused, NotAnswered) as error:
        if relay is not None:
            coding_job_tokens.revoke_one(connection.database, relay["token"], now=now)
        coding_job_tokens.revoke_one(connection.database, mcp.token, now=now)
        raise RpcError(
            RpcErrorCode.UNAVAILABLE,
            "Atlas can't reach your computer to send that follow-up right now.",
        ) from error
    if job.result is not None or job.state in ENDED or answered.result.get("restarted"):
        coding_jobs.followed_up(
            connection.database,
            job.job_id,
            task_id=task.id,
            give_up_at=now + LONGEST_JOB + _READ_ALLOWANCE,
        )
    stood = coding_jobs.find(connection.database, job.job_id)
    assert stood is not None
    return CodingJobReplyResult(
        card=coding_job_cards.view(task.session_id, stood, connection.database)
    )


async def reply(connection: RpcConnection, params: CodingJobReplyParams) -> CodingJobReplyResult:
    """Send a direct user follow-up or retry from a coding job's card or side pane."""
    text = params.text.strip()
    if not text:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Write a follow-up message to send.")
    job, task = _find_job_and_task(connection.database, params.job_id)
    coding_job_cards.clear_pending_permission(job.job_id)
    now = connection.accounts.clock().timestamp()
    if job.place == MAC:
        return await _reply_on_mac(connection, job, task, params, now)
    computer = whole_cloud_computer(connection.accounts.cloud_computer)
    secrets = _saved_secrets(connection.database, job.secret_names)
    agent = driver(job.agent, computer, secrets) if computer is not None else None
    runs_as = tasks.find(connection.database, job.runs_as)
    if agent is None or runs_as is None:
        raise RpcError(RpcErrorCode.UNAVAILABLE, "Atlas can't reach that coding job right now.")
    relay_obj: ModelRelay | None = None
    token: str | None = None
    if wants_relay(job.agent, job.secret_names):
        wire = relay_wire_of(connection.accounts.coding_wire)
        address = await model_relay_address() if wire is not None else None
        if wire is None or address is None:
            if requires_relay(job.agent):
                raise RpcError(
                    RpcErrorCode.UNAVAILABLE, "Atlas's model relay isn't ready right now."
                )
        else:
            token = coding_job_tokens.mint(
                connection.database, job_id=job.job_id, task_id=task.id, now=now
            )
            relay_obj = ModelRelay(address, token, wire=wire)
    asker = Asker(runs_as.session_id, runs_as.trigger, runs_as.id, runs_as.epoch)
    follow_up = FollowUp(text, params.mode, relay_obj, secrets=secrets or None)
    try:
        receipt = await agent.reply(job.job_id, follow_up, asker)
    except CloudComputerError as error:
        if token is not None:
            coding_job_tokens.revoke_one(connection.database, token, now=now)
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    if job.result is not None or job.state in ENDED:
        coding_jobs.followed_up(
            connection.database,
            job.job_id,
            task_id=task.id,
            give_up_at=now + LONGEST_JOB + _READ_ALLOWANCE,
        )
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    with contextlib.suppress(ProviderError, CloudComputerError):
        await coding_job_notices.kept(
            connection.database, agent, job.job_id, receipt, asker, using, now=now
        )
    stood = coding_jobs.find(connection.database, job.job_id)
    assert stood is not None
    return CodingJobReplyResult(
        card=coding_job_cards.view(task.session_id, stood, connection.database)
    )


CODING_JOB_ACTION_ANSWERS = (
    rpc(
        "coding_job.diff",
        diff,
        (
            "The changed files and bounded unified diff for a coding job, read where the job"
            " runs. Refused (-32602) for a job that doesn't exist or was deleted."
        ),
    ),
    rpc(
        "coding_job.reply",
        reply,
        (
            "Send a direct user follow-up, steer, or retry to a coding job from its card or"
            " side pane. Refused (-32602) for a job that doesn't exist or was deleted."
        ),
    ),
    rpc(
        "coding_job.open_folder",
        open_folder,
        "Open a local coding job's repository folder on the user's computer.",
    ),
)
