"""Where a coding job's repository is on the cloud computer, the one step that puts it there: the
user's picked Repository, its default branch (or the branch the launch's `starting_ref` names) with
all its history fetched through the server with the GitHub connection's token
(`connections.coding_job_github`), uploaded as a git bundle and cloned into `~/coding-jobs/<job
id>` with no remote. A greenfield ask (a new project) starts as Grok Bot's new_repo does, an
unpublished repository of its own there, until the user picks its name and visibility in a
question card and `publish_repository` makes it on their GitHub
(docs/adr/2026-11-12-a-new-project-is-published-only-on-the-users-answer.md); the run is told so
(`Place.note`). Either is set to commit as the user: their GitHub name and no-reply address (else
their name), since a coding job's commands see no global git settings. Only a picked Repository
can be launched on."""

import shlex
from dataclasses import dataclass

from atlas.connections import coding_job_github
from atlas.connections.coding_job_github import NotPicked
from atlas.connections.reach import NotConnected, reachable
from atlas.integrations.cloud_computer import CloudComputerError
from atlas.integrations.errors import ProviderError
from atlas.integrations.git_scratch import ScratchError
from atlas.store import coding_job_repositories
from atlas.store.coding_job_repositories import JobRepository
from atlas.store.users_name import users_name
from atlas.tools.cloud_computer_asks import ask_whole_cloud_computer
from atlas.tools.cloud_computer_copies import upload_to_cloud_computer
from atlas.tools.connected import using
from atlas.tools.registry import ToolContext

# Where each job's repository is made, one folder per job.
NEW_REPOSITORIES = "~/coding-jobs"
# The address a new repository's commits carry when GitHub isn't connected: one nobody owns.
_NO_ADDRESS = "coding-job@atlas.invalid"
# What the run is told of a new project's repository (Grok Bot's new_repo starts unpublished).
NEW_PROJECT_NOTE = (
    " It's a new project in a repository of its own on the cloud computer, not on GitHub yet."
    " Once its work is there, offer to publish it: ask the user in a question card for only its"
    " name, as a private Repository, then call publish_repository with their answer, visibility"
    " private and confirm: true. Never publish it before they answer, nor twice."
)


class NoRepository(Exception):
    """The job can't have the repository it named; its words say why, for the model."""


@dataclass(frozen=True)
class Place:
    """The folder the job's coding agent works in, as the cloud computer's file routes name one,
    and the picked Repository it came from (None for a greenfield job's repository that stays on
    the cloud computer), and what the run tells the user of it (the new Repository's address, or
    why it stays on the cloud computer)."""

    directory: str
    repository: JobRepository | None
    note: str = ""


async def repository(
    repo: str | None,
    *,
    new_repo: bool,
    draft: bool,
    job_id: str,
    context: ToolContext,
    starting_ref: str | None = None,
) -> Place:
    """Put the job's repository on the cloud computer. Raises NoRepository for a Repository the
    user didn't pick or GitHub didn't give, CloudComputerError when the cloud computer couldn't
    take it, and Stopped when the user pressed Stop meanwhile."""
    # A job's id is letters, digits and dashes, so the folder needs no quoting and `~` expands.
    folder = f"{NEW_REPOSITORIES}/{job_id}"
    if new_repo:
        lines = reachable(using(context), "repositories")
        name, address = (
            coding_job_github.identity(lines[0])
            if lines
            else (users_name(context.database) or "Atlas", _NO_ADDRESS)
        )
        await _run(
            context,
            f"{{ test -d {folder}/.git || git init -q -b main {folder}; }} &&"
            f" {_committing_as(folder, name, address)}",
            "make the new repository",
        )
        return Place(folder, None, NEW_PROJECT_NOTE)
    assert repo is not None
    try:
        chosen = await coding_job_github.picked(using(context), repo)
        checkout = await coding_job_github.checkout(chosen, starting_ref)
    except (NotPicked, NotConnected) as error:
        raise NoRepository(str(error)) from error
    except (ProviderError, ScratchError) as error:
        raise NoRepository(f"Atlas couldn't fetch {repo} from GitHub: {error}") from error
    named = _committing_as(folder, *coding_job_github.identity(chosen.line))
    if checkout.bundle is None:
        branch = shlex.quote(checkout.base_branch)
        await _run(context, f"git init -q -b {branch} {folder} && {named}", "check it out")
    else:
        bundle = f"{folder}.bundle"
        try:
            await upload_to_cloud_computer(context, bundle, checkout.bundle, at=bundle)
        except CloudComputerError as error:
            # A launch tried again finds its own bundle already there.
            if "already there" not in str(error):
                raise
        await _run(
            context,
            f"{{ test -d {folder}/.git || git clone -q --branch"
            f" {shlex.quote(checkout.base_branch)} -- {bundle} {folder}; }} && {named} && "
            f"{{ git remote remove origin 2>/dev/null || true; }} && rm -f -- {bundle}",
            "check it out",
        )
    task = context.task
    assert task is not None
    kept = JobRepository(
        job_id,
        task.id,
        chosen.line.connection.id,
        chosen.repository_id,
        chosen.full_name,
        checkout.base_branch,
        checkout.base_commit,
        draft,
        context.clock().timestamp(),
    )
    coding_job_repositories.keep(context.database, kept)
    return Place(folder, coding_job_repositories.find(context.database, job_id))


def _committing_as(folder: str, name: str, address: str) -> str:
    """The command that has the repository at `folder` commit as `name` and `address`."""
    return (
        f"cd {folder} && git config user.name {shlex.quote(name)} && "
        f"git config user.email {shlex.quote(address)}"
    )


async def _run(context: ToolContext, command: str, doing: str) -> None:
    made = await ask_whole_cloud_computer(
        context, lambda computer, asker: computer.run(command, 300, asker)
    )
    if made.exit_code != 0:
        raise CloudComputerError(
            f"Atlas couldn't {doing} on the cloud computer: {made.output[-500:]}"
        )
