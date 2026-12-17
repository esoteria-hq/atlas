"""Direct coding session RPCs over /ws: list attachable repos/folders (`coding_job.projects`),
list repo files (`coding_job.files`), start a direct coding session inside a chat
(`coding_job.start_direct`), hand off a session across harnesses (`coding_job.handoff`), answer
live harness permission prompts (`coding_job.permission_reply`), and run local git/editor actions
(`coding_job.git_action`)."""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any, cast

from atlas.api import coding_job_cards, mac_coding_jobs
from atlas.api.coding_direct_launch import (
    REPOSITORY,
    STARTING_REF,
    DirectLaunchSpec,
    FolderTarget,
    NewRepoTarget,
    RepoTarget,
    coding_computer,
    find_job_and_task,
    launch_direct_job,
    resolve_target,
)
from atlas.api.contracts.coding_jobs import (
    CodingJobFilesParams,
    CodingJobFilesResult,
    CodingJobGitActionParams,
    CodingJobGitActionResult,
    CodingJobHandoffParams,
    CodingJobHandoffResult,
    CodingJobPermissionReplyParams,
    CodingJobPermissionReplyResult,
    CodingJobProjectItem,
    CodingJobProjectsParams,
    CodingJobProjectsResult,
    CodingJobStartDirectParams,
    CodingJobStartDirectResult,
)
from atlas.api.contracts.mac_coding_jobs import (
    CodingFilesParams,
    CodingGitActionParams,
    CodingPermissionReplyParams,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.coding_agent_kinds import MAC
from atlas.config_coding_agents import agent_display_name
from atlas.connections import github
from atlas.connections.reach import NotConnected, Using, reachable
from atlas.devices.devices import NotAnswered, Refused
from atlas.integrations.errors import ProviderError
from atlas.store import github as github_store

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_PROJECTS_S = 15
_FILES_S = 10
_PERMISSION_S = 15
_GIT_ACTION_S = 60


async def projects(
    connection: RpcConnection, params: CodingJobProjectsParams
) -> CodingJobProjectsResult:
    del params
    computer = coding_computer(connection)
    project_items: list[CodingJobProjectItem] = []
    if computer is not None:
        with contextlib.suppress(NotAnswered, Refused, OSError, ValueError):
            answered = await connection.devices.ask(
                mac_coding_jobs.COMMANDS,
                "coding.projects",
                {},
                within_s=_PROJECTS_S,
                device_id=computer.device_id,
                changes=False,
            )
            raw_folders = cast(list[dict[str, Any]], answered.result.get("folders") or [])
            for folder in raw_folders:
                raw_origin = folder.get("origin")
                origin = cast(dict[str, Any], raw_origin) if isinstance(raw_origin, dict) else None
                repo_name = (
                    str(origin["repo"])
                    if origin is not None and origin.get("kind") == "github" and origin.get("repo")
                    else None
                )
                project_items.append(
                    CodingJobProjectItem(
                        name=str(folder["name"]),
                        path=str(folder["path"]),
                        branch=str(folder["branch"]) if folder.get("branch") else None,
                        repo=repo_name,
                    )
                )
    repositories = await _picked_repositories(connection)
    return CodingJobProjectsResult(
        projects=project_items,
        repositories=repositories,
        computer_connected=computer is not None,
        computer_name=computer.name if computer else None,
    )


async def _picked_repositories(connection: RpcConnection) -> list[str]:
    repositories: list[str] = []
    seen_repos: set[str] = set()
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    with contextlib.suppress(NotConnected, ProviderError, OSError):
        for line in reachable(using, "repositories"):
            chosen = set(github_store.selected(connection.database, line.connection.id))
            if not chosen:
                continue
            with contextlib.suppress(ProviderError, OSError):
                for repository in await github.available(line):
                    if int(repository["id"]) not in chosen:
                        continue
                    full_name = str(repository["full_name"])
                    lowered = full_name.lower()
                    if lowered not in seen_repos:
                        seen_repos.add(lowered)
                        repositories.append(full_name)
    return repositories


async def files(connection: RpcConnection, params: CodingJobFilesParams) -> CodingJobFilesResult:
    folder = params.folder
    job_id = params.job_id
    device_id: str | None = None
    if job_id is not None:
        job, _ = find_job_and_task(connection.database, job_id)
        if job.place != MAC:
            return CodingJobFilesResult()
        device_id = job.device_id
        folder = None
    elif folder is not None:
        if not folder.startswith("~/"):
            raise RpcError(RpcErrorCode.INVALID_PARAMS, "Project folder must start with '~/'.")
        computer = coding_computer(connection)
        device_id = computer.device_id if computer is not None else None
    if device_id is None:
        return CodingJobFilesResult()
    try:
        answered = await connection.devices.ask(
            mac_coding_jobs.COMMANDS,
            "coding.files",
            CodingFilesParams(
                folder=folder,
                job_id=job_id,
                query=params.query,
                limit=params.limit,
            ).model_dump(),
            within_s=_FILES_S,
            device_id=device_id,
            changes=False,
        )
    except (NotAnswered, Refused):
        return CodingJobFilesResult()
    raw_files = cast(list[object], answered.result.get("files") or [])
    return CodingJobFilesResult(files=[str(each) for each in raw_files])


async def start_direct(
    connection: RpcConnection, params: CodingJobStartDirectParams
) -> CodingJobStartDirectResult:
    target = resolve_target(
        folder=params.folder,
        repo=params.repo,
        new_repo=params.new_repo,
    )
    spec = DirectLaunchSpec(
        target=target,
        session_id=params.session_id,
        prompt=params.prompt,
        agent=params.agent,
        model=params.model,
        place=params.place,
        mode=params.mode,
        workspace_mode=params.workspace_mode,
        skills=tuple(params.skills),
        title=params.title or "",
        user_message=params.prompt.strip(),
    )
    return await launch_direct_job(connection, spec)


async def handoff(
    connection: RpcConnection, params: CodingJobHandoffParams
) -> CodingJobHandoffResult:
    prior, prior_task = find_job_and_task(connection.database, params.job_id)
    prior_agent_name = agent_display_name(prior.agent)
    target_agent_name = agent_display_name(params.target_agent)
    branch = (prior.result.branch if prior.result else None) or prior.work_branch
    summary = (
        (prior.result.summary if prior.result else None)
        or (prior.result.error if prior.result else None)
        or ""
    ).strip()
    note = params.note.strip() if params.note and params.note.strip() else None
    prompt_parts = [f"Handoff from {prior_agent_name} on “{prior.title}”."]
    if branch:
        prompt_parts.append(f"Continue from branch `{branch}`.")
    if summary:
        prompt_parts.append(f"Prior harness summary:\n{summary[:2500]}")
    if note:
        prompt_parts.append(f"Additional instructions:\n{note}")
    handoff_prompt = "\n\n".join(prompt_parts)
    if prior.folder is not None:
        starting_ref = branch if (branch and STARTING_REF.fullmatch(branch)) else None
        target: FolderTarget | RepoTarget | NewRepoTarget = FolderTarget(
            folder=prior.folder, starting_ref=starting_ref
        )
    elif REPOSITORY.fullmatch(prior.repo):
        target = RepoTarget(repo=prior.repo)
    else:
        target = NewRepoTarget()
    user_note = (
        f"Handed off “{prior.title}” to {target_agent_name}: {note}"
        if note
        else f"Handed off “{prior.title}” to {target_agent_name}."
    )
    spec = DirectLaunchSpec(
        target=target,
        session_id=prior_task.session_id,
        prompt=handoff_prompt,
        agent=params.target_agent,
        model=params.model,
        place=prior.place,
        mode="auto",
        workspace_mode="worktree",
        skills=(),
        title=prior.title,
        user_message=user_note,
        reply_prefix=f"Handed off from {prior_agent_name} to {target_agent_name}.",
    )
    started = await launch_direct_job(connection, spec)
    return CodingJobHandoffResult(card=started.card)


async def permission_reply(
    connection: RpcConnection, params: CodingJobPermissionReplyParams
) -> CodingJobPermissionReplyResult:
    job, _ = find_job_and_task(connection.database, params.job_id)
    coding_job_cards.clear_pending_permission(job.job_id)
    if job.place != MAC:
        return CodingJobPermissionReplyResult(accepted=False)
    try:
        answered = await connection.devices.ask(
            mac_coding_jobs.COMMANDS,
            "coding.permission_reply",
            CodingPermissionReplyParams(
                job_id=job.job_id,
                request_id=params.request_id,
                decision=params.decision,
                option_id=params.option_id,
            ).model_dump(),
            within_s=_PERMISSION_S,
            device_id=job.device_id,
            changes=True,
        )
    except (NotAnswered, Refused) as error:
        raise RpcError(
            RpcErrorCode.UNAVAILABLE,
            "Atlas can't reach your computer to answer that permission request right now.",
        ) from error
    return CodingJobPermissionReplyResult(accepted=bool(answered.result.get("accepted")))


async def git_action(
    connection: RpcConnection, params: CodingJobGitActionParams
) -> CodingJobGitActionResult:
    job, _ = find_job_and_task(connection.database, params.job_id)
    if job.place != MAC:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Git and editor actions are only available for local coding jobs on your computer.",
        )
    message = params.message.strip() if params.message and params.message.strip() else None
    if params.action == "commit" and message is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Provide a commit message.")
    editor = params.editor.strip() if params.editor and params.editor.strip() else None
    try:
        answered = await connection.devices.ask(
            mac_coding_jobs.COMMANDS,
            "coding.git_action",
            CodingGitActionParams(
                job_id=job.job_id,
                action=params.action,
                message=message,
                editor=editor,
            ).model_dump(),
            within_s=_GIT_ACTION_S,
            device_id=job.device_id,
            changes=params.action != "open_editor",
        )
    except (NotAnswered, Refused) as error:
        raise RpcError(
            RpcErrorCode.UNAVAILABLE,
            f"Atlas can't reach your computer to run {params.action} right now.",
        ) from error
    raw_pr = answered.result.get("pr_url")
    return CodingJobGitActionResult(
        ok=bool(answered.result.get("ok")),
        detail=str(answered.result.get("detail") or ""),
        pr_url=str(raw_pr) if isinstance(raw_pr, str) and raw_pr else None,
    )


CODING_DIRECT_ANSWERS = (
    rpc(
        "coding_job.projects",
        projects,
        "List local project folders and picked GitHub repositories for the coding composer.",
    ),
    rpc(
        "coding_job.files",
        files,
        "List tracked files in a local project folder or active coding job for @file mentions.",
    ),
    rpc(
        "coding_job.start_direct",
        start_direct,
        "Start a direct coding harness session inside a chat without an intermediate LLM hop.",
    ),
    rpc(
        "coding_job.handoff",
        handoff,
        "Hand off a coding job to another coding harness on the same repo or worktree.",
    ),
    rpc(
        "coding_job.permission_reply",
        permission_reply,
        "Answer a live permission prompt from an interactive coding harness.",
    ),
    rpc(
        "coding_job.git_action",
        git_action,
        "Run a direct commit, push+PR, or open-in-editor action on a local coding job.",
    ),
)
