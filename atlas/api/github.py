"""GitHub selection is a user operation; unavailable repositories never gain local authority."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sqlite3
import subprocess
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Protocol, cast
from urllib.parse import quote

import httpx

from atlas import paths as atlas_paths
from atlas.api.contracts.github import (
    GitHubConnectionParams,
    GitHubPrPreview,
    GitHubPrPreviewParams,
    GitHubPrPreviewResult,
    GitHubPrState,
    GitHubRepositoriesResult,
    GitHubRepository,
    GitHubSelectParams,
    GitHubSelectResult,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.connections import github as github_conn
from atlas.connections.github import available
from atlas.connections.github_work import connection as reach_connection
from atlas.connections.reach import NotConnected, Reach, Using, reachable
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object
from atlas.integrations.providers import Providers
from atlas.store import github

_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_PR_CACHE_TTL_SECONDS = 300.0
_PR_CACHE_MAX = 200
_PR_LOOKUP_TIMEOUT_SECONDS = 10.0
_GH_PASSTHROUGH_ENV = (
    "HOME",
    "USER",
    "LOGNAME",
    "XDG_CONFIG_HOME",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GH_HOST",
    "GH_CONFIG_DIR",
)

_PR_PREVIEW_CACHE: dict[tuple[str, str, int], tuple[float, GitHubPrPreview]] = {}


class Accounts(Protocol):
    @property
    def providers(self) -> Providers: ...
    @property
    def clock(self) -> Callable[[], datetime]: ...


class Connection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def accounts(self) -> Accounts: ...


class _QuietReach(Reach):
    """Read-only Reach for PR previews: tries once with a fresh token, never marks broken."""

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T:
        if self.connection.state == "needs_reconnect":
            raise ProviderError("needs_reconnect", "Connection needs reconnecting.")
        providers = self.using.providers
        token = await providers.token(
            self.provider,
            self.connection.id,
            now=self.now(),
            in_logs=self.connection.in_logs,
            refused=None,
        )
        try:
            return await request(token)
        except ProviderError as error:
            if error.kind != "token_refused":
                raise
            refreshed = await providers.token(
                self.provider,
                self.connection.id,
                now=self.now(),
                in_logs=self.connection.in_logs,
                refused=token,
            )
            return await request(refreshed)


def _valid_slug(value: str) -> str:
    cleaned = value.strip()
    if not cleaned or cleaned in {".", ".."} or not _SEGMENT_RE.fullmatch(cleaned):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Invalid GitHub repository path.")
    return cleaned


def _pr_state_of(raw: dict[str, object]) -> GitHubPrState:
    if raw.get("merged") is True or raw.get("merged_at"):
        return "merged"
    state = str(raw.get("state") or "").lower()
    if state == "closed":
        return "closed"
    if raw.get("draft") is True:
        return "draft"
    return "open"


def _int_field(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _as_dict(value: object) -> dict[str, object]:
    return cast(dict[str, object], value) if isinstance(value, dict) else {}


def _build_pr_preview(
    owner: str, repo: str, number: int, payload: dict[str, object]
) -> GitHubPrPreview | None:
    raw_title = payload.get("title")
    title = raw_title.strip() if isinstance(raw_title, str) else ""
    if not title:
        return None
    user = _as_dict(payload.get("user"))
    author_raw = user.get("login")
    author = author_raw.strip() if isinstance(author_raw, str) else ""
    head = _as_dict(payload.get("head"))
    head_raw = head.get("ref")
    head_branch = head_raw.strip() if isinstance(head_raw, str) else ""
    base = _as_dict(payload.get("base"))
    base_raw = base.get("ref")
    base_branch = base_raw.strip() if isinstance(base_raw, str) else ""
    url_raw = payload.get("html_url")
    url = (
        url_raw.strip()
        if isinstance(url_raw, str) and url_raw.strip()
        else f"https://github.com/{owner}/{repo}/pull/{number}"
    )
    return GitHubPrPreview(
        owner=owner,
        repo=repo,
        number=number,
        title=title,
        state=_pr_state_of(payload),
        author=author,
        head_branch=head_branch,
        base_branch=base_branch,
        additions=_int_field(payload.get("additions")),
        deletions=_int_field(payload.get("deletions")),
        url=url,
    )


def _fetch_pr_via_gh(owner: str, repo: str, number: int) -> dict[str, object] | None:
    gh = shutil.which("gh") or shutil.which("gh", path=atlas_paths.PROGRAMS)
    if gh is None:
        return None
    env = {
        **atlas_paths.program_environment(),
        **{k: v for k in _GH_PASSTHROUGH_ENV if (v := os.environ.get(k)) is not None},
        "GH_PROMPT_DISABLED": "1",
        "NO_COLOR": "1",
        "LC_ALL": "C",
    }
    try:
        done = subprocess.run(
            [gh, "api", f"repos/{owner}/{repo}/pulls/{number}"],
            env=env,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8.0,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0 or not done.stdout.strip():
        return None
    try:
        parsed: object = json.loads(done.stdout)
    except json.JSONDecodeError:
        return None
    return cast(dict[str, object], parsed) if isinstance(parsed, dict) else None


def clear_pr_preview_cache() -> None:
    """Clear the in-memory PR preview TTL cache (used in tests)."""
    _PR_PREVIEW_CACHE.clear()


def _cached_pr(owner: str, repo: str, number: int, now: float) -> GitHubPrPreview | None:
    key = (owner.lower(), repo.lower(), number)
    entry = _PR_PREVIEW_CACHE.get(key)
    if entry is None:
        return None
    stored_at, preview = entry
    if not (0.0 <= now - stored_at < _PR_CACHE_TTL_SECONDS):
        _PR_PREVIEW_CACHE.pop(key, None)
        return None
    return preview


def _remember_pr(preview: GitHubPrPreview, now: float) -> None:
    key = (preview.owner.lower(), preview.repo.lower(), preview.number)
    _PR_PREVIEW_CACHE.pop(key, None)
    _PR_PREVIEW_CACHE[key] = (now, preview)
    while len(_PR_PREVIEW_CACHE) > _PR_CACHE_MAX:
        del _PR_PREVIEW_CACHE[next(iter(_PR_PREVIEW_CACHE))]


async def _fetch_pr_via_connections(
    connection: Connection, owner: str, repo: str, number: int
) -> GitHubPrPreview | None:
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    reaches = reachable(using, "repositories")
    if not reaches:
        return None
    quoted_owner = quote(owner, safe="")
    quoted_repo = quote(repo, safe="")
    for reach in reaches:
        quiet = _QuietReach(reach.connection, reach.provider, reach.using, reach.clients)
        try:
            selected = set(github.selected(reach.using.database, reach.connection.id))
            if selected:
                repo_info = json_object(
                    await github_conn.request(quiet, "GET", f"/repos/{quoted_owner}/{quoted_repo}")
                )
                if repo_info.get("id") not in selected:
                    continue
            raw_pr = json_object(
                await github_conn.request(
                    quiet, "GET", f"/repos/{quoted_owner}/{quoted_repo}/pulls/{number}"
                )
            )
        except (ProviderError, httpx.HTTPError):
            continue
        if preview := _build_pr_preview(owner, repo, number, raw_pr):
            return preview
    return None


async def pr_preview(
    connection: Connection, params: GitHubPrPreviewParams
) -> GitHubPrPreviewResult:
    owner = _valid_slug(params.owner)
    repo = _valid_slug(params.repo)
    now = connection.accounts.clock().timestamp()
    if hit := _cached_pr(owner, repo, params.number, now):
        return GitHubPrPreviewResult(pr=hit)
    preview: GitHubPrPreview | None = None
    try:
        async with asyncio.timeout(_PR_LOOKUP_TIMEOUT_SECONDS):
            preview = await _fetch_pr_via_connections(connection, owner, repo, params.number)
            if preview is None:
                raw_gh = await asyncio.to_thread(_fetch_pr_via_gh, owner, repo, params.number)
                if raw_gh is not None:
                    preview = _build_pr_preview(owner, repo, params.number, raw_gh)
    except TimeoutError:
        preview = None
    if preview is not None:
        _remember_pr(preview, now)
    return GitHubPrPreviewResult(pr=preview)


async def repositories(
    connection: Connection, params: GitHubConnectionParams
) -> GitHubRepositoriesResult:
    try:
        line = reach_connection(
            Using(connection.database, connection.accounts.providers, connection.accounts.clock),
            params.connection_id,
        )
        choices = await available(line)
    except (NotConnected, ProviderError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return GitHubRepositoriesResult(
        repositories=[
            GitHubRepository.model_validate({k: r[k] for k in GitHubRepository.model_fields})
            for r in choices
        ],
        selected_ids=github.selected(connection.database, params.connection_id),
    )


async def select(connection: Connection, params: GitHubSelectParams) -> GitHubSelectResult:
    choices = await repositories(
        connection, GitHubConnectionParams(connection_id=params.connection_id)
    )
    if not set(params.repository_ids).issubset({r.id for r in choices.repositories}):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Select repositories GitHub currently grants.")
    github.select(connection.database, params.connection_id, params.repository_ids)
    return GitHubSelectResult(accepted=True)


GITHUB_ANSWERS = (
    rpc("github.repositories", repositories, "List available and selected GitHub repositories."),
    rpc("github.select", select, "Select GitHub repository access explicitly."),
    rpc(
        "github.pr_preview",
        pr_preview,
        (
            "Read-only preview metadata for a GitHub pull request using a connected GitHub "
            "account or local `gh` CLI when available."
        ),
    ),
)
