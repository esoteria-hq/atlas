"""GitHub requests with fresh Server tokens and explicit selected-repository checks."""

import sqlite3
from typing import Any, Protocol, cast
from urllib.parse import quote

from atlas.connections.line import Line
from atlas.integrations import github_http
from atlas.integrations.errors import ProviderError
from atlas.store import github as store
from atlas.store.connections import Connection


class _Run(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...

    @property
    def user_said(self) -> tuple[str, ...]: ...


class GitHubLine(Line, Protocol):
    """A `Line` on one of the user's GitHub connections (a `Reach`), with the connection and the run
    its repository checks read."""

    @property
    def connection(self) -> Connection: ...

    @property
    def using(self) -> _Run: ...


async def request(
    line: GitHubLine, method: str, path: str, body: dict[str, Any] | None = None
) -> Any:
    return await line.call(
        lambda token: github_http.request(line.http, token, method, path, body, now=line.now())
    )


async def available(line: GitHubLine) -> list[dict[str, Any]]:
    """Through the GitHub App, those it is installed on that the user can see; with a token of the
    user's own, which carries GitHub's OAuth scopes as an App's never does, the user's own."""
    if line.connection.scopes:
        return await _own(line)
    result: list[dict[str, Any]] = []
    for page in range(1, 11):
        body = await request(line, "GET", f"/user/installations?per_page=100&page={page}")
        installations = cast(list[dict[str, Any]], body["installations"])
        for install in installations:
            for repo_page in range(1, 11):
                repos = await request(
                    line,
                    "GET",
                    f"/user/installations/{int(install['id'])}/repositories?per_page=100&page={repo_page}",
                )
                entries = cast(list[dict[str, Any]], repos["repositories"])
                result.extend(entries)
                if len(entries) < 100:
                    break
            else:
                raise ProviderError("failed", "GitHub repository listing exceeded its bound.")
        if len(installations) < 100:
            return list({int(r["id"]): r for r in result}.values())
    raise ProviderError("failed", "GitHub installation listing exceeded its bound.")


async def _own(line: GitHubLine) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for page in range(1, 11):
        repos = cast(
            list[dict[str, Any]],
            await request(line, "GET", f"/user/repos?per_page=100&page={page}"),
        )
        result.extend(repos)
        if len(repos) < 100:
            return list({int(r["id"]): r for r in result}.values())
    raise ProviderError("failed", "GitHub repository listing exceeded its bound.")


_REPO_CACHE_TTL = 60.0
_REPO_CACHE_MAX = 256
_REPO_CACHE: dict[tuple[str, int], tuple[float, str]] = {}


async def _cached_repository(
    line: GitHubLine, repository_id: int, now: float
) -> dict[str, Any] | None:
    cache_key = (line.connection.id, repository_id)
    cached = _REPO_CACHE.get(cache_key)
    if cached is None or not (0.0 <= now - cached[0] < _REPO_CACHE_TTL):
        return None
    try:
        current = await request(line, "GET", "/repos/" + quote(cached[1], safe="/"))
    except ProviderError as error:
        if error.kind not in {"not_found", "not_allowed"}:
            raise
        _REPO_CACHE.pop(cache_key, None)
        return None
    if int(current["id"]) == repository_id:
        return cast(dict[str, Any], current)
    _REPO_CACHE.pop(cache_key, None)
    return None


def _remember_repository(cache_key: tuple[str, int], now: float, full_name: str) -> None:
    _REPO_CACHE.pop(cache_key, None)
    _REPO_CACHE[cache_key] = (now, full_name)
    while len(_REPO_CACHE) > _REPO_CACHE_MAX:
        del _REPO_CACHE[next(iter(_REPO_CACHE))]


async def repository(line: GitHubLine, repository_id: int) -> dict[str, Any]:
    if repository_id not in store.selected(line.using.database, line.connection.id):
        raise ProviderError("not_allowed", "This repository is not selected in Settings.")
    now = line.now()
    if (hit := await _cached_repository(line, repository_id, now)) is not None:
        return hit
    cache_key = (line.connection.id, repository_id)
    for repo in await available(line):
        if int(repo["id"]) == repository_id:
            name = quote(str(repo["full_name"]), safe="/")
            current = await request(line, "GET", "/repos/" + name)
            if int(current["id"]) == repository_id:
                _remember_repository(cache_key, now, str(current["full_name"]))
                return cast(dict[str, Any], current)
    raise ProviderError(
        "not_allowed", "GitHub no longer grants access to that selected repository."
    )
