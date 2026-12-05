"""GitHub requests with fresh Server tokens and explicit selected-repository checks."""

from typing import Any, cast
from urllib.parse import quote

from atlas.connections.reach import NotConnected, Reach, Using, reachable
from atlas.integrations import github_http
from atlas.integrations.errors import ProviderError
from atlas.store import github as store


def connection(using: Using, connection_id: str) -> Reach:
    for line in reachable(using, "repositories"):
        if line.connection.id == connection_id:
            return line
    raise NotConnected("Connect GitHub in Settings and select the existing repositories to use.")


async def request(line: Reach, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    return await line.call(
        lambda token: github_http.request(line.http, token, method, path, body, now=line.now())
    )


async def available(line: Reach) -> list[dict[str, Any]]:
    """The repositories the connection reaches: through the GitHub App, those it is installed
    on that the user can see; with a token of the user's own, which carries GitHub's OAuth scopes
    as the App's never does (a pasted one, or Esoteria's OAuth app's), the user's own."""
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


async def _own(line: Reach) -> list[dict[str, Any]]:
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


async def repository(line: Reach, repository_id: int) -> dict[str, Any]:
    # Re-read selection and provider availability on every operation, including reconciliation.
    if repository_id not in store.selected(line.using.database, line.connection.id):
        raise ProviderError("not_allowed", "This repository is not selected in Settings.")
    for repo in await available(line):
        if int(repo["id"]) == repository_id:
            name = quote(str(repo["full_name"]), safe="/")
            current = await request(line, "GET", "/repos/" + name)
            if int(current["id"]) == repository_id:
                return cast(dict[str, Any], current)
    raise ProviderError(
        "not_allowed", "GitHub no longer grants access to that selected repository."
    )
