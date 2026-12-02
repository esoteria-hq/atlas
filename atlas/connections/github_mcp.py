"""GitHub's own MCP server reached on the user's GitHub connection: its tools as the shared app
tools offer them, each call checked against `atlas.github_sheet` and the Repositories the user
picked, read again on every call, before anything is sent. A merge is sent only while GitHub says
the pull request merges cleanly and every check on its head (its check runs and its commit
statuses) has passed, read before its card is made and again just before it is sent; a pull
request with no checks at all only when the user's own words named it and said to merge it anyway.
A check GitHub fails to answer sends nothing and says so, never that the call may have run."""

from collections.abc import Awaitable
from typing import TYPE_CHECKING, Any, Literal, cast
from urllib.parse import quote

import httpx

from atlas.connections.clients import Line
from atlas.github_sheet import (
    GITHUB,
    MERGE,
    URL,
    merges_anyway,
    needs_author,
    refused,
)
from atlas.integrations import mcp
from atlas.integrations.app_actions import AppAction
from atlas.integrations.errors import ProviderError
from atlas.store import github as store

if TYPE_CHECKING:
    from atlas.connections.reach import Reach

type CheckState = Literal["passed", "failed", "waiting"]

_HEADERS = GITHUB.route.headers
# How a completed check run ends without holding a merge back (GitHub's check run conclusions).
_PASSED = frozenset({"success", "neutral", "skipped"})
# How a commit status stands, by its state (GitHub's commit statuses).
_STATUS: dict[str, CheckState] = {
    "success": "passed",
    "failure": "failed",
    "error": "failed",
    "pending": "waiting",
}
# Pages read of a commit's check runs or statuses, 100 each, before GitHub's listing is given up.
_PAGES = 10


class GitHubActions:
    async def actions(self, line: Line) -> list[AppAction]:
        listed = await line.call(
            lambda token: mcp.list_tools(line.http, URL, token, server="GitHub", headers=_HEADERS)
        )
        return [
            AppAction(t.name, t.description, t.input_schema, annotations=t.annotations)
            for t in listed
        ]

    async def waits_on_card(self, line: Line, action: str, arguments: dict[str, Any]) -> bool:
        """Whether the change waits on the user's exact click whatever the request covers: what
        other people see, and closing or reopening an issue someone else opened. Raises
        ProviderError for a call never sent (`not_allowed`, a merge GitHub's checks hold back
        among them), or one whose check GitHub didn't answer."""
        reach = cast("Reach", line)
        await _checking(_refuse(reach, action, arguments))
        if action in GITHUB.seen_by_others:
            return True
        if needs_author(action, arguments):
            return await _checking(_opened_by_someone_else(reach, arguments))
        return False

    async def run(self, line: Line, action: str, arguments: dict[str, Any]) -> dict[str, Any]:
        reach = cast("Reach", line)
        await _checking(_refuse(reach, action, arguments))
        return await _call(reach, action, arguments)


async def _checking[T](check: Awaitable[T]) -> T:
    """What `check` found, before anything is sent. Raises ProviderError, never one that says the
    call may have run: GitHub failing on its side, or not answering, sent nothing yet."""
    try:
        return await check
    except ProviderError as error:
        if error.kind == "not_allowed":
            raise
        raise ProviderError(error.kind, f"Nothing was sent: {error}") from error
    except httpx.HTTPError as error:
        raise ProviderError(
            "failed", "Nothing was sent: GitHub didn't answer Atlas's check. Try again in a moment."
        ) from error


async def _refuse(line: "Reach", action: str, arguments: dict[str, Any]) -> None:
    """Raises ProviderError (`not_allowed`) for a call Atlas never sends: what GitHub's sheet
    refuses, a Repository the user didn't pick, or a merge GitHub's checks hold back."""
    if (why := refused(action, arguments, await _picked(line))) is not None:
        raise ProviderError("not_allowed", why)
    if action == MERGE and (why := await _merge_held(line, arguments)) is not None:
        raise ProviderError("not_allowed", why)


async def _merge_held(line: "Reach", arguments: dict[str, Any]) -> str | None:
    """Why the pull request isn't merged now, else None: it isn't open, GitHub hasn't worked out
    whether it merges cleanly or says it doesn't, a check on its head failed or hasn't finished,
    or it has no checks at all and the user didn't name it and say to merge it anyway
    (docs/adr/2026-11-07-atlas-merges-a-pull-request-when-its-checks-pass.md)."""
    from atlas.connections import github

    number = str(arguments.get("pullNumber") or "")
    if not number.isdigit():
        return "Not merged: name the pull request by its pullNumber. Nothing was sent."
    name = quote(f"{arguments['owner']}/{arguments['repo']}", safe="/")
    pull = cast(dict[str, Any], await github.request(line, "GET", f"/repos/{name}/pulls/{number}"))
    held = f"Not merged: pull request #{number}"
    if pull.get("merged") or pull.get("state") != "open":
        return f"{held} is {'merged' if pull.get('merged') else 'closed'}. Nothing was sent."
    if pull.get("mergeable") is None:
        return (
            f"Not merged: GitHub hasn't yet worked out whether pull request #{number} can be"
            " merged. Nothing was sent. Try again in a moment."
        )
    if pull["mergeable"] is False:
        base = cast(dict[str, Any], pull.get("base") or {}).get("ref") or "its base branch"
        return (
            f"{held} has conflicts with {base}. Nothing was sent. They need resolving before it"
            " can be merged."
        )
    head = str(cast(dict[str, Any], pull.get("head") or {}).get("sha") or "")
    checks = await _checks_on(line, name, head)
    if not checks and not merges_anyway(line.using.user_said, int(number)):
        return (
            f"{held} has no checks at all. Nothing was sent. With no check run or commit status"
            " on its head, it is merged only when the user names it and says to merge it anyway."
        )
    failed = [check for check, state in checks if state == "failed"]
    waiting = [check for check, state in checks if state == "waiting"]
    if failed or waiting:
        finished = "hasn't" if len(waiting) == 1 else "haven't"
        why = f"{_checks(failed)} failed" if failed else f"{_checks(waiting)} {finished} finished"
        return f"{held}'s {why}. Nothing was sent. It can be merged once its checks pass."
    return None


async def _checks_on(line: "Reach", name: str, head: str) -> list[tuple[str, CheckState]]:
    """Every check on the commit `head`, by its name and how it stands: its check runs (the
    latest of each name) and its commit statuses (the latest of each context), as GitHub lists
    them."""
    runs = await _listed(line, f"/repos/{name}/commits/{head}/check-runs", "check_runs")
    statuses = await _listed(line, f"/repos/{name}/commits/{head}/status", "statuses")
    checks: list[tuple[str, CheckState]] = [(str(r.get("name")), _run_state(r)) for r in runs]
    for status in statuses:
        state: CheckState = _STATUS.get(str(status.get("state")), "waiting")
        checks.append((str(status.get("context")), state))
    return checks


async def _listed(line: "Reach", path: str, key: str) -> list[dict[str, Any]]:
    """Every item of GitHub's paged listing at `path`, under `key` in each page."""
    from atlas.connections import github

    items: list[dict[str, Any]] = []
    for page in range(1, _PAGES + 1):
        listed = await github.request(line, "GET", f"{path}?per_page=100&page={page}")
        found = cast(list[dict[str, Any]], listed.get(key) or [])
        items += found
        if len(found) < 100:
            return items
    raise ProviderError("failed", f"GitHub's listing of {key} exceeded its bound.")


def _run_state(run: dict[str, Any]) -> CheckState:
    if run.get("status") != "completed":
        return "waiting"
    return "passed" if run.get("conclusion") in _PASSED else "failed"


def _checks(names: list[str]) -> str:
    """`names` as a sentence names them: "check test", "checks lint and test"."""
    if len(names) == 1:
        return f"check {names[0]}"
    return f"checks {', '.join(names[:-1])} and {names[-1]}"


async def _opened_by_someone_else(line: "Reach", arguments: dict[str, Any]) -> bool:
    """Whether the issue was opened by anyone but the user, by GitHub's own id for them (which a
    renamed login keeps)."""
    read = await _call(
        line,
        "issue_read",
        {
            "method": "get",
            "owner": arguments["owner"],
            "repo": arguments["repo"],
            "issue_number": arguments.get("issue_number"),
        },
    )
    user = read.get("user")
    author = cast(dict[str, Any], user).get("id") if isinstance(user, dict) else None
    return author is None or str(author) != line.connection.account_key


async def _call(line: "Reach", action: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return await line.call(
        lambda token: mcp.call_tool(
            line.http, URL, token, action, arguments, server="GitHub", headers=_HEADERS
        )
    )


async def _picked(line: "Reach") -> dict[str, str]:
    """Each Repository the user picked that GitHub still grants, by its lower-case full name,
    with its default branch."""
    # Imported here: GitHub's connection module reaches connections through `reach`, which
    # builds this module's actions.
    from atlas.connections import github

    selected = set(store.selected(line.using.database, line.connection.id))
    return {
        str(repo["full_name"]).lower(): str(repo.get("default_branch") or "")
        for repo in await github.available(line)
        if int(repo["id"]) in selected
    }
