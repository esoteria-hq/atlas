"""A coding job's Repository on GitHub, through the server: the picked Repository a launch names,
or the private one made on the user's account for a greenfield launch (`made`), its history
checked out as a git bundle for the cloud computer (`checkout`), and, when the job is
done, its Work branch pushed and its pull request opened or updated (`publish`), all with the
GitHub connection's token, which never leaves the server; and the pull request the user's Mac
opened for a job there, kept as the server's own is once GitHub confirms it (`opened_on_the_mac`)
(`docs/adr/2026-11-07-a-coding-jobs-pushes-go-through-the-server-and-its-pull-request-needs-no-card.md`).

The rules a push keeps are checked here, on the job's work as the cloud computer bundled it, in
the engine's own throwaway repository: only the job's Work branch, never forced (the new commit
must have the start and what GitHub's Work branch already holds behind it), nothing changed under
`.github/` (its workflows, the actions they use, and the files that set what runs and who
reviews). A push that breaks one is refused with the reason, nothing sent. The pull request needs
no card: the check was the job's launch. Its description is the coding agent's summary with the
screenshots and recordings it names, linked from the server (`coding_job_artifacts`), a line saying
its code runs in the Repository's CI, and the coding agent credited. Running `publish` again ends
the same: it reads GitHub's Work branch and pull requests before writing either."""

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any, cast
from urllib.parse import quote

from atlas.coding_agent_kinds import AGENT_NAMES
from atlas.coding_job_results import Result
from atlas.connections import coding_job_artifacts, github, github_work
from atlas.connections.reach import NotConnected, Reach, Using, reachable
from atlas.integrations import github_git
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.coding_agents import model_relay_address
from atlas.integrations.errors import ProviderError
from atlas.integrations.git_scratch import ScratchError, scratch
from atlas.store import coding_job_repositories
from atlas.store import github as selections
from atlas.store.coding_job_repositories import JobRepository
from atlas.store.coding_jobs import Job

# What sets the Repository's CI and its reviews on GitHub: its workflows, the actions they use
# and Dependabot's, CODEOWNERS' settings. A change there runs with the Repository's secrets or
# changes who must review, so a coding job never makes one.
GITHUB_SETTINGS = ".github/"
# The branch a new project's history becomes on GitHub, its default.
NEW_PROJECT_BRANCH = "main"
# What a pull request's description says of where its code runs.
RUNS_IN_CI = (
    "\n\nThis pull request's code runs in the repository's CI when it is opened and on each push,"
    " as any pull request's does: review it before you merge."
)
# How much of the coding agent's summary a pull request's description holds.
_BODY_CHARS = 60_000
# A pull request's address on GitHub: its Repository (owner/name) and number.
_PULL_REQUEST = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)/?")


class NotPicked(LookupError):
    """The launch named a Repository the user didn't pick (or GitHub isn't connected)."""


class NotPushed(Exception):
    """A push the rules refuse, or GitHub refused: nothing was sent. Its words say why."""


class NotMade(Exception):
    """GitHub didn't let Atlas make a Repository on the user's account; its words say what the
    user grants for it."""


# What the run tells the user when GitHub won't let Atlas's GitHub App make a Repository.
NO_ADMINISTRATION = (
    "GitHub didn't let Atlas make a Repository on the user's account: Atlas's GitHub App needs"
    " GitHub's Administration permission (read and write) for that, which the user accepts on"
    " github.com under Settings, Applications, Installed GitHub Apps, Atlas. Until then this new"
    " project stays on the cloud computer and nothing is pushed. Tell the user so plainly."
)


@dataclass(frozen=True)
class Picked:
    """A picked Repository and the GitHub account it is reached through."""

    line: Reach
    repository_id: int
    full_name: str


@dataclass(frozen=True)
class Checkout:
    """The Repository as the cloud computer gets it: a bundle of its default branch with all its
    history (None for a Repository with no commits yet), that branch, and its commit."""

    bundle: bytes | None
    base_branch: str
    base_commit: str | None


async def picked(using: Using, full_name: str) -> Picked:
    """The picked Repository `full_name` names (owner/name, any case). Raises NotPicked."""
    for line in reachable(using, "repositories"):
        chosen = set(selections.selected(using.database, line.connection.id))
        for repository in await github.available(line):
            if int(repository["id"]) in chosen and str(repository["full_name"]).lower() == (
                full_name.strip().lower()
            ):
                identity = int(repository["id"])
                scoped = github_work.scoped(line, identity)
                return Picked(scoped, identity, str(repository["full_name"]))
    raise NotPicked(
        f"{full_name} isn't one of the Repositories the user picked for Atlas. A coding job works"
        " only in a picked Repository: ask the user to pick it in Settings, under GitHub, or name"
        " one they picked (ListGitHubRepositories lists them)."
    )


# A Repository name GitHub takes: letters, digits, dots, dashes and underscores.
REPOSITORY_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


async def made(line: Reach, *, name: str, private: bool, job_id: str) -> tuple[int, str]:
    """The empty Repository `name` the user picked in a question card, made private on their own
    GitHub account (a new project is never made public) and picked for Atlas: its id and full
    name. Made again for the same job it finds the one it made, its description naming the job.
    Raises NotMade when the name is taken by another or GitHub refuses Atlas's GitHub App (no
    Administration permission), ProviderError when GitHub didn't answer."""
    said = f"Made by Atlas for coding job {job_id}."
    body = {"name": name, "description": said, "private": private, "auto_init": False}
    try:
        answer = await github.request(line, "POST", "/user/repos", body)
    except ProviderError as error:
        if error.kind == "not_allowed":
            raise NotMade(NO_ADMINISTRATION) from error
        if error.status != 422:
            raise
        owner = quote(line.connection.address, safe="")
        answer = await github.request(line, "GET", f"/repos/{owner}/{quote(name, safe='')}")
        if job_id not in str(answer.get("description") or ""):
            raise NotMade(
                f"{line.connection.address}/{name} is taken on GitHub. Ask the user for another"
                " name with a question card."
            ) from error
    database, connection = line.using.database, line.connection.id
    picks = selections.selected(database, connection)
    if int(answer["id"]) not in picks:
        selections.select(database, connection, [*picks, int(answer["id"])])
    return int(answer["id"]), str(answer["full_name"])


async def published_as_new(line: Reach, full_name: str, work_branch: str, work: bytes) -> str:
    """A new project's whole history (`work`, the bundle of its Work branch) pushed as the `main`
    of the empty Repository `full_name` just made for it, keeping the rules every push keeps but
    one: nothing under `.github/`. Its commit. Raises NotPushed for a push the rules or GitHub
    refuse, ProviderError when GitHub didn't answer."""
    heads = await line.call(
        lambda token: github_git.branches(line.http, token, full_name, pushing=True)
    )
    current = heads.get(NEW_PROJECT_BRANCH)
    async with scratch() as here:
        try:
            tip = await here.take_bundle(work, work_branch)
        except ScratchError as error:
            raise NotPushed(
                f"Nothing was pushed: the job's work couldn't be read ({error})."
            ) from error
        if current == tip:
            return tip
        if current is not None:
            raise NotPushed(
                f"Nothing was pushed: {full_name} isn't empty, and Atlas never force-pushes."
            )
        if changed := await here.touching(tip, [], GITHUB_SETTINGS):
            raise NotPushed(
                f"Nothing was pushed: {len(changed)} of the job's commits change {GITHUB_SETTINGS},"
                " which sets what the Repository's CI runs with its secrets and who reviews, and a"
                " coding job never changes it."
            )
        pack = await here.pack(tip, [])
    refused = await line.call(
        lambda token: github_git.push(
            line.http, token, full_name, branch=NEW_PROJECT_BRANCH, old=None, new=tip, pack=pack
        )
    )
    if refused is not None:
        raise NotPushed(f"GitHub refused the push to {NEW_PROJECT_BRANCH}: {refused}")
    return tip


def identity(line: Reach) -> tuple[str, str]:
    """The name and address the job's commits are made with: the user's on GitHub, with GitHub's
    private no-reply address, so GitHub counts them as the user's, as it does the push."""
    login = line.connection.address
    member = line.connection.account_key
    address = f"{member}+{login}" if member.isdigit() else login
    return line.connection.name or login, f"{address}@users.noreply.github.com"


async def checkout(chosen: Picked, starting_ref: str | None = None) -> Checkout:
    """The Repository's branch `starting_ref` names (its default branch when none) with all its
    history, fetched from GitHub; the job's pull request goes back to that branch. Raises
    NotPicked for a branch GitHub doesn't have, ProviderError and ScratchError."""
    line = chosen.line
    repository = await github.repository(line, chosen.repository_id)
    full_name = str(repository["full_name"])
    branch = (starting_ref or "").removeprefix("refs/heads/") or str(repository["default_branch"])
    heads = await line.call(lambda token: github_git.branches(line.http, token, full_name))
    base = heads.get(branch)
    if base is None and starting_ref:
        raise NotPicked(
            f"{full_name} has no branch {branch} on GitHub. Name one of its branches as"
            " starting_ref, or leave it out for its default branch."
        )
    if base is None:
        return Checkout(None, branch, None)
    pack = await line.call(lambda token: github_git.fetch(line.http, token, full_name, [base]))
    async with scratch() as repository_here:
        await repository_here.take_pack(pack, {branch: base})
        return Checkout(await repository_here.bundle(branch), branch, base)


async def settle(
    using: Using,
    job: Job,
    result: Result,
    work: Callable[[], Awaitable[bytes | None]],
    artifacts: Callable[[], Awaitable[list[tuple[str, bytes]]]] | None = None,
) -> Result:
    """`result` with what the server did with the job's work: for a job in a picked Repository
    that ended done, its Work branch pushed and its pull request's address (`pr_url`), or why
    nothing was pushed (`not_pushed`); any other job's result as it is. `work` reads the cloud
    computer's bundle of the Work branch, `artifacts` the screenshots and recordings its summary
    names, kept as files of the job's chat for its card whatever the job's end, and linked in its
    pull request. Raises ProviderError or CloudComputerError when GitHub or the cloud computer
    didn't answer, to be tried again; never sends twice."""
    kept = coding_job_repositories.find(using.database, job.job_id)
    branch = job.work_branch
    pushes = kept is not None and branch is not None and result.state == "done"
    try:
        found = await artifacts() if artifacts and result.ended and result.artifacts else []
    except CloudComputerError:
        # Only its pull request waits on them; a card without its tiles still tells its end.
        if pushes:
            raise
        found = []
    now = using.clock().timestamp()
    coding_job_artifacts.kept(using.database, job, found, now=now)
    if kept is None or branch is None or not pushes:
        return result
    if result.branch and result.branch != branch and result.commits:
        return replace(
            result,
            not_pushed=f"Nothing was pushed: the coding agent committed on {result.branch}, not"
            f" on its Work branch {branch}, and only that branch goes to GitHub.",
        )
    bundle = await work()
    if bundle is None:
        if kept.pr_url:
            return replace(result, pr_url=kept.pr_url)
        return replace(
            result,
            not_pushed="It made no commits on its Work branch, so nothing was pushed and no pull"
            " request opened.",
        )
    shown = coding_job_artifacts.linked(
        using.database,
        job,
        found,
        relay=await model_relay_address() if found else None,
        now=now,
    )
    try:
        published = await publish(
            using,
            kept,
            work_branch=branch,
            work=bundle,
            title=job.title,
            summary=result.summary,
            agent=job.agent,
            shown=shown,
        )
    except (NotPushed, NotConnected) as refused:
        return replace(result, not_pushed=str(refused))
    except ProviderError as error:
        if error.kind in ("failed", "rate_limited"):
            raise
        return replace(result, not_pushed=f"Nothing was pushed: {error}")
    return replace(result, pr_url=published.pr_url)


async def publish(
    using: Using,
    job: JobRepository,
    *,
    work_branch: str,
    work: bytes,
    title: str,
    summary: str,
    agent: str,
    shown: list[tuple[str, str]],
) -> JobRepository:
    """Push `work` (the cloud computer's bundle of the Work branch) and open or update the job's
    pull request from the job's title and its coding agent's summary with the screenshots and
    recordings `shown` links (each its name and link), credited to that coding agent (`agent`, as
    the job keeps it) by the name the user reads it as. Raises NotPushed for
    a push the rules or GitHub refuse; ProviderError when GitHub didn't answer, to be tried
    again."""
    line = github_work.scoped(github.connection(using, job.connection_id), job.repository_id)
    try:
        await github.repository(line, job.repository_id)
    except ProviderError as error:
        if error.kind == "not_allowed":
            raise NotPushed(f"Nothing was pushed: {error}") from error
        raise
    job = await _push(line, job, work_branch, work)
    database = using.database
    owner = job.full_name.split("/")[0]
    body = {"title": title[:256], "body": _description(summary, agent, job.job_id, shown)}
    prefix = "/repos/" + quote(job.full_name, safe="/")
    number = job.pr_number
    if number is None:
        listed = await github.request(
            line,
            "GET",
            f"{prefix}/pulls?state=open&head={quote(owner + ':' + work_branch, safe='')}",
        )
        open_ones = [
            p for p in cast(list[dict[str, Any]], listed) if p["head"]["ref"] == work_branch
        ]
        number = int(open_ones[0]["number"]) if open_ones else None
    if number is None:
        answer = await github.request(
            line,
            "POST",
            f"{prefix}/pulls",
            {**body, "head": work_branch, "base": job.base_branch, "draft": job.draft},
        )
    else:
        answer = await github.request(line, "PATCH", f"{prefix}/pulls/{number}", body)
    number = int(answer["number"])
    url = str(answer.get("html_url") or f"https://github.com/{job.full_name}/pull/{number}")
    return coding_job_repositories.opened(database, job, number, url, now=using.clock().timestamp())


async def _push(line: Reach, job: JobRepository, branch: str, work: bytes) -> JobRepository:
    """GitHub's Work branch moved to the work's commit, once it keeps the rules."""
    full_name = job.full_name
    heads = await line.call(
        lambda token: github_git.branches(line.http, token, full_name, pushing=True)
    )
    current = heads.get(branch)
    wanted = [sha for sha in (heads.get(job.base_branch), current) if sha]
    async with scratch() as here:
        if wanted:
            pack = await line.call(
                lambda token: github_git.fetch(line.http, token, full_name, wanted)
            )
            await here.take_pack(pack, {})
        try:
            tip = await here.take_bundle(work, branch)
        except ScratchError as error:
            raise NotPushed(
                f"Nothing was pushed: the job's work doesn't build on {job.base_branch} as GitHub"
                f" has it ({error})."
            ) from error
        if tip == current:
            return coding_job_repositories.pushed(line.using.database, job, tip)
        if job.base_commit and not await here.descends(job.base_commit, tip):
            raise NotPushed(
                f"Nothing was pushed: the job rewrote the history it started from on"
                f" {job.base_branch}, and Atlas never force-pushes."
            )
        if current and not await here.descends(current, tip):
            raise NotPushed(
                f"Nothing was pushed: the job's {branch} no longer has the commits GitHub's"
                f" {branch} holds, so pushing it would rewrite them, and Atlas never force-pushes."
            )
        already = [sha for sha in (job.base_commit, current) if sha]
        if changed := await here.touching(tip, already, GITHUB_SETTINGS):
            raise NotPushed(
                f"Nothing was pushed: {len(changed)} of the job's commits change"
                f" {GITHUB_SETTINGS}, which sets what the Repository's CI runs with its secrets"
                " and who reviews, and a coding job never changes it."
            )
        pack = await here.pack(tip, [*already, *wanted])
    refused = await line.call(
        lambda token: github_git.push(
            line.http, token, full_name, branch=branch, old=current, new=tip, pack=pack
        )
    )
    if refused is not None:
        raise NotPushed(f"GitHub refused the push to {branch}: {refused}")
    return coding_job_repositories.pushed(line.using.database, job, tip)


async def opened_on_the_mac(
    using: Using, job: Job, url: str, *, now: float
) -> JobRepository | None:
    """Keep the Repository and number of the pull request at `url` that the user's Mac opened for
    `job`, as the server's own are kept, so GitHub's news of it reaches the job's run: only in a
    picked Repository, and only when GitHub says its head is, in that Repository, the branch the
    job ended on (its Work branch unless it made or renamed another, which the Mac pushes). None
    for any other. Raises ProviderError when GitHub didn't answer, to be tried again."""
    found = _PULL_REQUEST.fullmatch(url.strip())
    branch = (job.result.branch if job.result else None) or job.work_branch
    if found is None or branch is None:
        return None
    number = int(found[2])
    try:
        chosen = await picked(using, found[1])
        pull = cast(
            dict[str, Any],
            await github.request(
                chosen.line, "GET", f"/repos/{quote(chosen.full_name, safe='/')}/pulls/{number}"
            ),
        )
    except (NotPicked, NotConnected):
        return None
    except ProviderError as error:
        if error.kind in ("failed", "rate_limited"):
            raise
        return None
    head, base = _object(pull.get("head")), _object(pull.get("base"))
    from_repository = str(_object(head.get("repo")).get("full_name") or "").lower()
    if head.get("ref") != branch or from_repository != chosen.full_name.lower():
        return None
    kept = JobRepository(
        job.job_id,
        job.task_id,
        chosen.line.connection.id,
        chosen.repository_id,
        chosen.full_name,
        str(base.get("ref") or ""),
        None,
        bool(pull.get("draft")),
        now,
    )
    coding_job_repositories.keep(using.database, kept)
    return coding_job_repositories.opened(
        using.database, kept, number, str(pull.get("html_url") or url), now=now
    )


def _object(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _description(summary: str, agent: str, job_id: str, shown: list[tuple[str, str]]) -> str:
    """The coding agent's summary and the screenshots and recordings it names, that its code runs
    in the Repository's CI, ending with the coding agent that made the work."""
    said = summary.strip() or "The coding agent left no summary."
    made_by = f"\n\n---\nMade by {AGENT_NAMES.get(agent, 'a coding agent')} (coding job {job_id})."
    told = coding_job_artifacts.described(shown) + RUNS_IN_CI
    return said[: _BODY_CHARS - len(told) - len(made_by)] + told + made_by
