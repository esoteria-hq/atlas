"""Direct coding job launch helpers shared by `coding_job.start_direct` and `coding_job.handoff`:
target/harness resolution, session creation, desktop (`coding.start`) and cloud computer startup,
and chat history + `coding_job.card` persistence."""

from __future__ import annotations

import contextlib
import re
import shlex
import sqlite3
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from atlas import coding_mcp_route, config, model_relay_route
from atlas.api import coding_job_cards, mac_coding_jobs
from atlas.api.contracts.coding_jobs import (
    CodingJobPlace,
    CodingJobStartDirectResult,
)
from atlas.api.contracts.mac_coding_jobs import (
    CodingHarnessSpec,
    CodingMcpBridge,
    CodingRelay,
    CodingStartParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.rpc_errors import RpcError
from atlas.coding_agent_kinds import (
    ACP,
    ATLAS,
    CLOUD_COMPUTER,
    DEFAULT_AGENT,
    LONGEST_JOB,
    MAC,
    TAKES_CODING_JOBS,
    AcpHarness,
    CodingAgentName,
    CodingExecutionMode,
    CodingWorkspaceMode,
    model_refused,
    requires_relay,
    wants_relay,
    wire_agent,
)
from atlas.coding_job_results import from_the_mac
from atlas.config_coding_agents import (
    agent_display_name,
    harness_spec_for,
    offered_coding_agents,
)
from atlas.connections import coding_job_github
from atlas.connections.coding_job_github import NotPicked
from atlas.connections.reach import NotConnected, Using, reachable
from atlas.devices.devices import NotAnswered, OnTheLine, Refused
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.cloud_computer_answers import NameTaken
from atlas.integrations.cloud_computer_coding import ModelRelay
from atlas.integrations.cloud_computer_config import (
    cloud_computer_configured,
    whole_cloud_computer,
)
from atlas.integrations.cloud_computer_files import upload_pieces
from atlas.integrations.cloud_computer_types import Asker
from atlas.integrations.coding_agents import Launch, driver, model_relay_address, relay_wire_of
from atlas.integrations.errors import ProviderError
from atlas.integrations.git_scratch import ScratchError
from atlas.store import (
    closing_word_jobs,
    coding_agent_choices,
    coding_job_repositories,
    coding_job_tokens,
    coding_jobs,
    tasks,
)
from atlas.store import sessions as stored_sessions
from atlas.store.coding_job_repositories import JobRepository
from atlas.store.coding_jobs import Job
from atlas.store.db import transaction
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.users_name import users_name

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_START_S = 60
_READ_ALLOWANCE = 600
REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
STARTING_REF = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._/-]*$")
_NO_ADDRESS = "coding-job@atlas.invalid"
_CLOUD_JOBS_DIR = "~/coding-jobs"


@dataclass(frozen=True)
class FolderTarget:
    """A local Project folder on the user's computer."""

    folder: str
    starting_ref: str | None = None


@dataclass(frozen=True)
class RepoTarget:
    """A GitHub repository (`owner/name`)."""

    repo: str
    starting_ref: str | None = None


@dataclass(frozen=True)
class NewRepoTarget:
    """A brand-new empty repository created for this coding job."""


type DirectTarget = FolderTarget | RepoTarget | NewRepoTarget


@dataclass(frozen=True)
class DirectLaunchSpec:
    """Validated parameters for starting or handing off a direct coding job in a chat."""

    target: DirectTarget
    prompt: str
    mode: CodingExecutionMode
    workspace_mode: CodingWorkspaceMode
    skills: tuple[str, ...]
    user_message: str
    title: str = ""
    reply_prefix: str = ""
    session_id: str | None = None
    agent: str | None = None
    model: str | None = None
    place: CodingJobPlace | None = None


@dataclass(frozen=True)
class _PreparedRun:
    session_id: str
    job_id: str
    work_branch: str
    title: str
    prompt: str
    brief: str
    agent: CodingAgentName
    model: str | None
    harness: AcpHarness | None
    place: CodingJobPlace
    computer: OnTheLine | None
    skills: tuple[str, ...]
    task: tasks.Task
    now: float


def coding_computer(connection: RpcConnection) -> OnTheLine | None:
    """First connected desktop with Commands enabled that accepts coding jobs, or None."""
    candidates = [
        device
        for device in connection.devices.switched_on(mac_coding_jobs.COMMANDS)
        if device.platform in TAKES_CODING_JOBS
    ]
    return candidates[0] if candidates else None


def find_job_and_task(database: sqlite3.Connection, job_id: str) -> tuple[Job, tasks.Task]:
    job = coding_jobs.find(database, job_id)
    task = tasks.find(database, job.task_id) if job else None
    if job is None or task is None or job.deleted_at is not None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "There's no such coding job.")
    return job, task


def resolve_target(
    *,
    folder: str | None,
    repo: str | None,
    new_repo: bool,
    starting_ref: str | None = None,
) -> DirectTarget:
    chosen = sum(bool(x) for x in (folder is not None, repo is not None, new_repo))
    if chosen != 1:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Choose exactly one target: a local folder, a GitHub repository, or a new project.",
        )
    if folder is not None:
        if not folder.startswith("~/"):
            raise RpcError(RpcErrorCode.INVALID_PARAMS, "Project folder must start with '~/'.")
        return FolderTarget(folder=folder, starting_ref=starting_ref)
    if repo is not None:
        if not REPOSITORY.fullmatch(repo):
            raise RpcError(RpcErrorCode.INVALID_PARAMS, "Repository must be named as owner/name.")
        return RepoTarget(repo=repo, starting_ref=starting_ref)
    return NewRepoTarget()


async def launch_direct_job(
    connection: RpcConnection, spec: DirectLaunchSpec
) -> CodingJobStartDirectResult:
    """Validate `spec`, start the coding harness on the desktop or cloud computer, record the
    job and chat reply referencing it, and publish its card."""
    prepared = _prepare_run(connection, spec)
    if prepared.place == MAC:
        job, result = await _start_on_mac(connection, spec, prepared)
    else:
        job, result = await _start_on_cloud(connection, spec, prepared)
    return _record_started_job(connection, spec, prepared, job, result)


def _prepare_run(connection: RpcConnection, spec: DirectLaunchSpec) -> _PreparedRun:
    cleaned_prompt = spec.prompt.strip()
    if not cleaned_prompt:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Write a prompt to start the coding session.")
    agent, model, harness = _resolve_agent_and_model(connection.database, spec.agent, spec.model)
    place = _resolve_place(connection, agent, spec.place, target=spec.target)
    computer = coding_computer(connection) if place == MAC else None
    if place == MAC and computer is None:
        raise RpcError(
            RpcErrorCode.UNAVAILABLE, "Your computer isn't connected to Atlas right now."
        )
    now = connection.accounts.clock().timestamp()
    title = _title_of(cleaned_prompt, spec.title)
    session_id = _ensure_chat_session(connection, spec.session_id, now, title)
    job_id = f"job-{uuid.uuid4().hex[:24]}"
    work_branch = f"atlas/{job_id}"
    cleaned_skills = _clean_skills(spec.skills)
    brief = _direct_brief(spec, work_branch, cleaned_skills)
    user_msg_id = stored_sessions.add_message(
        connection.database,
        session_id,
        stored_sessions.Message("user", spec.user_message),
        now=now,
    )
    task = tasks.written(
        connection.database,
        session_id,
        user_msg_id,
        instruction=cleaned_prompt,
        trigger="chat",
        toolset="chat",
        result=f"Started {agent_display_name(agent)}.",
        now=now,
    )
    return _PreparedRun(
        session_id=session_id,
        job_id=job_id,
        work_branch=work_branch,
        title=title,
        prompt=cleaned_prompt,
        brief=brief,
        agent=agent,
        model=model,
        harness=harness,
        place=place,
        computer=computer,
        skills=cleaned_skills,
        task=task,
        now=now,
    )


def _record_started_job(
    connection: RpcConnection,
    spec: DirectLaunchSpec,
    run: _PreparedRun,
    job: Job,
    result: Any,
) -> CodingJobStartDirectResult:
    coding_jobs.started(
        connection.database,
        job,
        give_up_at=run.now + LONGEST_JOB + _READ_ALLOWANCE,
    )
    coding_jobs.heard(connection.database, run.job_id, result, now=run.now)
    stood = coding_jobs.find(connection.database, run.job_id)
    assert stood is not None
    card = coding_job_cards.view(run.session_id, stood, connection.database)
    reply_text = spec.reply_prefix or f"Started {card.agent} on {card.project}."
    with transaction(connection.database):
        reply_msg_id = stored_sessions.add_message(
            connection.database,
            run.session_id,
            stored_sessions.Message(
                "assistant",
                reply_text,
                display_metadata=DisplayMetadata(private=True, sent=True),
            ),
            now=run.now,
            task_id=run.task.id,
        )
        closing_word_jobs.keep(connection.database, reply_msg_id, [run.job_id])
    coding_jobs.show_again(connection.database, run.job_id)
    return CodingJobStartDirectResult(session_id=run.session_id, card=card)


def _title_of(prompt: str, explicit: str = "") -> str:
    cleaned = " ".join(explicit.split())
    if cleaned:
        return cleaned[:120]
    first_line = (
        " ".join(prompt.strip().splitlines()[0].split()) if prompt.strip() else "Coding job"
    )
    return first_line[:80] if len(first_line) <= 80 else first_line[:77].rstrip() + "..."


def _clean_skills(skills: tuple[str, ...]) -> tuple[str, ...]:
    seen: list[str] = []
    for raw in skills:
        cleaned = raw.strip()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
        if len(seen) >= 20:
            break
    return tuple(seen)


def _direct_brief(spec: DirectLaunchSpec, work_branch: str, skills: tuple[str, ...]) -> str:
    parts = ["Atlas started this direct coding session for the user."]
    match spec.target:
        case FolderTarget(folder=folder) if spec.workspace_mode == "direct":
            parts.append(f"You are working directly in the user's project folder ({folder}).")
        case FolderTarget(folder=folder):
            parts.append(
                f"You are working in an isolated git worktree of {folder} on branch {work_branch}."
            )
        case RepoTarget(repo=repo):
            parts.append(f"You are working on {repo} on branch {work_branch}.")
        case NewRepoTarget():
            parts.append(f"You are working in a new project repository on branch {work_branch}.")
    mode_notes = {
        "plan": (
            "Execution mode is Plan: inspect the codebase and propose a clear plan without"
            " modifying files or running destructive commands."
        ),
        "build": (
            "Execution mode is Build: make targeted changes and request user permission before"
            " running sensitive commands or edits."
        ),
        "auto": (
            "Execution mode is Auto: investigate, implement the change, run relevant tests, and"
            " summarize what changed."
        ),
    }
    parts.append(mode_notes[spec.mode])
    if skills:
        parts.append(
            "Use these Atlas skills for this task: "
            + ", ".join(skills)
            + " (read their full SKILL.md via the Atlas Context MCP tool `atlas_skills_read`)."
        )
    parts.append(
        "Read-only Atlas context (memory, Rolodex, documents, skills, chat history) is available"
        " through the Atlas Context MCP server when needed."
    )
    return " ".join(parts)


async def _mcp_bridge(
    connection: RpcConnection, job_id: str, task_id: str, now: float
) -> CodingMcpBridge:
    token = coding_job_tokens.mint(connection.database, job_id=job_id, task_id=task_id, now=now)
    relay_addr = await model_relay_address()
    public = model_relay_route.public_url_of(relay_addr) if relay_addr else None
    profile = config.profile_name()
    url = coding_mcp_route.address(public, profile) if public else coding_mcp_route.path(profile)
    return CodingMcpBridge(url=url, token=token)


def _resolve_agent_and_model(
    database: sqlite3.Connection,
    requested_agent: str | None,
    requested_model: str | None,
) -> tuple[CodingAgentName, str | None, AcpHarness | None]:
    choices = coding_agent_choices.read(database)
    offered = set(offered_coding_agents())
    agent = requested_agent or (choices.default if choices.default in offered else DEFAULT_AGENT)
    if agent not in offered:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, f"Coding harness {agent!r} isn't available.")
    model = requested_model.strip() if requested_model and requested_model.strip() else None
    if model is not None and (refused := model_refused(agent, model)) is not None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, refused)
    harness: AcpHarness | None = None
    if wire_agent(agent) == ACP:
        harness = harness_spec_for(agent)
        if harness is None:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                f"Coding harness {agent_display_name(agent)} isn't configured.",
            )
        if model is None and harness.model is not None:
            model = harness.model
    return agent, model, harness


def _resolve_place(
    connection: RpcConnection,
    agent: CodingAgentName,
    requested_place: CodingJobPlace | None,
    *,
    target: DirectTarget,
) -> CodingJobPlace:
    if isinstance(target, FolderTarget):
        if requested_place == CLOUD_COMPUTER:
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "Local project folders run on your computer, not the cloud computer.",
            )
        return MAC
    if requested_place is not None:
        return requested_place
    choices = coding_agent_choices.read(connection.database)
    remembered = choices.place(agent) if agent != ATLAS else None
    has_mac = coding_computer(connection) is not None
    has_cloud = config.has_cloud_computer()
    if remembered == MAC and has_mac:
        return MAC
    if remembered == CLOUD_COMPUTER and has_cloud:
        return CLOUD_COMPUTER
    return MAC if has_mac or not has_cloud else CLOUD_COMPUTER


def _ensure_chat_session(
    connection: RpcConnection, session_id: str | None, now: float, title: str
) -> str:
    if session_id is not None:
        found = stored_sessions.find_session(connection.database, session_id)
        live = connection.sessions.get(session_id)
        if found is not None and found.source != "chat":
            raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, f"No chat session {session_id!r}.")
        if found is None and live is None:
            raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, f"No session {session_id!r}.")
        if found is None:
            stored_sessions.create_session(
                connection.database,
                session_id,
                source="chat",
                model=config.language_model().model,
                now=now,
            )
        connection.attach(connection.sessions.open(session_id))
        return session_id
    live = connection.sessions.create()
    connection.attach(live)
    stored_sessions.create_session(
        connection.database,
        live.id,
        source="chat",
        model=config.language_model().model,
        now=now,
    )
    stored_sessions.set_title(connection.database, live.id, title, source="derived")
    return live.id


def _harness_payload(harness: AcpHarness | None) -> CodingHarnessSpec | None:
    if harness is None:
        return None
    return CodingHarnessSpec(
        id=harness.id,
        name=harness.name,
        command=harness.command,
        args=list(harness.args),
        state_dirs=list(harness.state_dirs),
    )


async def _mac_relay(connection: RpcConnection, run: _PreparedRun) -> CodingRelay | None:
    if not wants_relay(run.agent, ()):
        return None
    relay_wire = relay_wire_of(connection.accounts.coding_wire)
    if relay_wire is None:
        if requires_relay(run.agent):
            raise RpcError(RpcErrorCode.UNAVAILABLE, "Atlas's model relay isn't ready right now.")
        return None
    address = await model_relay_address() or model_relay_route.path(config.profile_name())
    token = coding_job_tokens.mint(
        connection.database, job_id=run.job_id, task_id=run.task.id, now=run.now
    )
    return CodingRelay(base_url=address, token=token, wire=relay_wire)


async def _start_on_mac(
    connection: RpcConnection, spec: DirectLaunchSpec, run: _PreparedRun
) -> tuple[Job, Any]:
    computer = run.computer
    assert computer is not None
    wire = wire_agent(run.agent)
    assert wire is not None
    relay = await _mac_relay(connection, run)
    mcp = await _mcp_bridge(connection, run.job_id, run.task.id, run.now)
    match spec.target:
        case FolderTarget(folder=folder, starting_ref=starting_ref):
            repo_arg, folder_arg, ref_arg = None, folder, starting_ref
            kept_as = folder.rstrip("/").rsplit("/", 1)[-1]
        case RepoTarget(repo=repo, starting_ref=starting_ref):
            repo_arg, folder_arg, ref_arg = repo, None, starting_ref
            kept_as = repo
        case NewRepoTarget():
            repo_arg, folder_arg, ref_arg = None, None, None
            kept_as = f"~/Atlas/coding-jobs/{run.job_id}/repo"
    start_params = CodingStartParams(
        job_id=run.job_id,
        agent=wire,
        repo=repo_arg,
        folder=folder_arg,
        starting_ref=ref_arg,
        work_branch=run.work_branch,
        title=run.title,
        prompt=run.prompt,
        brief=run.brief,
        draft=False,
        relay=relay,
        attachments=[],
        model=run.model,
        secrets={},
        harness=_harness_payload(run.harness),
        mode=spec.mode,
        workspace_mode=spec.workspace_mode,
        skills=list(run.skills),
        mcp=mcp,
    )
    try:
        answered = await connection.devices.ask(
            mac_coding_jobs.COMMANDS,
            "coding.start",
            start_params.model_dump(),
            within_s=_START_S,
            device_id=computer.device_id,
            changes=True,
        )
    except (Refused, NotAnswered) as error:
        coding_job_tokens.revoke(connection.database, job_id=run.job_id, now=run.now)
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    job = Job(
        job_id=run.job_id,
        task_id=run.task.id,
        agent=run.agent,
        place=MAC,
        repo=kept_as,
        title=run.title,
        work_branch=run.work_branch,
        started_at=run.now,
        result=None,
        device_id=computer.device_id,
        model=run.model,
        folder=folder_arg,
        platform=computer.platform,
    )
    result = from_the_mac(run.agent, answered.result, cloud_computer=cloud_computer_configured())
    return job, result


async def _prepare_cloud_repo(
    connection: RpcConnection, spec: DirectLaunchSpec, run: _PreparedRun, asker: Asker
) -> tuple[str, str]:
    computer = whole_cloud_computer(connection.accounts.cloud_computer)
    assert computer is not None
    directory = f"{_CLOUD_JOBS_DIR}/{run.job_id}"
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    if isinstance(spec.target, NewRepoTarget):
        lines = reachable(using, "repositories")
        name, email = (
            coding_job_github.identity(lines[0])
            if lines
            else (users_name(connection.database) or "Atlas", _NO_ADDRESS)
        )
        cmd = (
            f"{{ test -d {directory}/.git || git init -q -b main {directory}; }} && "
            f"cd {directory} && git config user.name {shlex.quote(name)} && "
            f"git config user.email {shlex.quote(email)}"
        )
        made = await computer.run(cmd, 300, asker)
        if made.exit_code != 0:
            raise CloudComputerError(
                "Atlas couldn't make the new repository on the cloud computer:"
                f" {made.output[-500:]}"
            )
        return directory, directory
    assert isinstance(spec.target, RepoTarget)
    try:
        chosen = await coding_job_github.picked(using, spec.target.repo)
        checkout = await coding_job_github.checkout(chosen, spec.target.starting_ref)
    except (NotPicked, NotConnected, ProviderError, ScratchError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    name, email = coding_job_github.identity(chosen.line)
    named = (
        f"cd {directory} && git config user.name {shlex.quote(name)} && "
        f"git config user.email {shlex.quote(email)}"
    )
    if checkout.bundle is None:
        branch = shlex.quote(checkout.base_branch)
        cmd = f"git init -q -b {branch} {directory} && {named}"
    else:
        bundle = f"{directory}.bundle"
        with contextlib.suppress(NameTaken):
            await upload_pieces(
                bundle, checkout.bundle, lambda body: computer.files("upload", body, asker)
            )
        cmd = (
            f"{{ test -d {directory}/.git || git clone -q --branch"
            f" {shlex.quote(checkout.base_branch)} -- {bundle} {directory}; }} && {named} && "
            f"{{ git remote remove origin 2>/dev/null || true; }} && rm -f -- {bundle}"
        )
    made = await computer.run(cmd, 300, asker)
    if made.exit_code != 0:
        raise CloudComputerError(
            f"Atlas couldn't check out {spec.target.repo} on the cloud computer:"
            f" {made.output[-500:]}"
        )
    kept = JobRepository(
        job_id=run.job_id,
        task_id=run.task.id,
        connection_id=chosen.line.connection.id,
        repository_id=chosen.repository_id,
        full_name=chosen.full_name,
        base_branch=checkout.base_branch,
        base_commit=checkout.base_commit,
        draft=False,
        made_at=run.now,
    )
    coding_job_repositories.keep(connection.database, kept)
    return directory, chosen.full_name


async def _cloud_relay(connection: RpcConnection, run: _PreparedRun) -> ModelRelay | None:
    if not wants_relay(run.agent, ()):
        return None
    wire = relay_wire_of(connection.accounts.coding_wire)
    address = await model_relay_address() if wire is not None else None
    if wire is None or address is None:
        if requires_relay(run.agent):
            raise RpcError(RpcErrorCode.UNAVAILABLE, "Atlas's model relay isn't ready right now.")
        return None
    token = coding_job_tokens.mint(
        connection.database, job_id=run.job_id, task_id=run.task.id, now=run.now
    )
    return ModelRelay(address, token, wire=wire)


async def _start_on_cloud(
    connection: RpcConnection, spec: DirectLaunchSpec, run: _PreparedRun
) -> tuple[Job, Any]:
    computer = whole_cloud_computer(connection.accounts.cloud_computer)
    if computer is None or not cloud_computer_configured():
        raise RpcError(
            RpcErrorCode.UNAVAILABLE, "No cloud computer is configured for this Atlas profile."
        )
    agent_driver = driver(run.agent, computer)
    if agent_driver is None:
        raise RpcError(
            RpcErrorCode.UNAVAILABLE,
            f"Coding harness {agent_display_name(run.agent)} isn't available on the cloud"
            " computer.",
        )
    relay_obj = await _cloud_relay(connection, run)
    asker = Asker(run.task.session_id, run.task.trigger, run.task.id, run.task.epoch)
    try:
        directory, kept_as = await _prepare_cloud_repo(connection, spec, run, asker)
        launched = Launch(
            job_id=run.job_id,
            directory=directory,
            prompt=run.prompt,
            brief=run.brief,
            work_branch=run.work_branch,
            relay=relay_obj,
            model=run.model,
            harness=run.harness,
        )
        receipt = await agent_driver.start(launched, asker)
    except CloudComputerError as error:
        coding_job_tokens.revoke(connection.database, job_id=run.job_id, now=run.now)
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    except RpcError:
        coding_job_tokens.revoke(connection.database, job_id=run.job_id, now=run.now)
        raise
    job = Job(
        job_id=run.job_id,
        task_id=run.task.id,
        agent=run.agent,
        place=CLOUD_COMPUTER,
        repo=kept_as,
        title=run.title,
        work_branch=run.work_branch,
        started_at=run.now,
        result=None,
        model=run.model,
    )
    return job, agent_driver.result(receipt)
