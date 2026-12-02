"""Following the coding jobs tasks launched, as background commands are followed, by the same
reading pass (`command_notices.read_each`): each job's receipt is read by its id until it ends,
keeping how it ended for its run to be told (`store.coding_jobs`). A receipt is read only while
the cloud computer is awake, never waking it, and without claiming the task that launched the job
(the coding routes keep a job's receipt readable past its task's lease). A job done in a picked
Repository has its Work branch pushed and its pull request opened by the server before its end is
kept, so the run is told the pull request's address (`connections.coding_job_github.settle`). A
read, a push or a pull request that fails for any reason is tried again on the next pass, the
other jobs read meanwhile; a job still unread past its time limit and allowance is taken as ended,
its outcome unknown."""

import sqlite3
from datetime import UTC, datetime
from functools import partial

from atlas.api.command_notices import read_each
from atlas.coding_job_results import Result
from atlas.connections import coding_job_github
from atlas.connections.reach import Using
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_coding import CodingJobReceipt
from atlas.integrations.coding_agents import CodingAgentDriver, driver
from atlas.integrations.errors import ProviderError
from atlas.store import coding_jobs, task_folders
from atlas.store.coding_jobs import Followed

# What a job is taken to have ended with when nothing ever said how it ended.
GAVE_UP = Result(
    state="unknown",
    error="Atlas couldn't read how it ended: the cloud computer didn't say by its time limit.",
)


async def follow(
    database: sqlite3.Connection, computer: CloudComputer, now: float, using: Using | None = None
) -> None:
    """Read every followed job's receipt once, while the cloud computer is awake, settling a done
    job's work on GitHub through `using` (none: a job's end is kept as it is). Never raises for
    one job's read."""

    async def read(followed: Followed) -> None:
        agent = driver(followed.agent, computer)
        if agent is None:
            return
        at = datetime.fromtimestamp(now, UTC)
        folder = task_folders.folder_of(database, followed.session_id, now=at)
        asker = Asker(
            followed.session_id, followed.trigger, followed.task_id, followed.epoch, folder=folder
        )
        receipt = await agent.status_if_awake(followed.job_id, asker)
        await kept(database, agent, followed.job_id, receipt, asker, using, now=now)

    await read_each(
        coding_jobs.following(database),
        now,
        read=read,
        gave_up=lambda followed: coding_jobs.observed(database, followed.job_id, GAVE_UP, now=now),
        named=lambda followed: f"coding job {followed.job_id}",
        again=(CloudComputerError, ProviderError),
    )


async def kept(
    database: sqlite3.Connection,
    agent: CodingAgentDriver,
    job_id: str,
    receipt: CodingJobReceipt,
    asker: Asker,
    using: Using | None,
    *,
    now: float,
) -> Result:
    """Keep what a read of the job's receipt shows (`coding_jobs.observed`), whoever read it (this
    pass, or the card's Stop), a done job's work settled on GitHub first through `using`, so its
    end is kept the same way whichever read saw it. Raises ProviderError or CloudComputerError,
    keeping nothing, when GitHub or the cloud computer can't take that now: the next pass tries
    again."""
    result = agent.result(receipt)
    job = coding_jobs.find(database, job_id)
    if result.ended and using is not None and job is not None:
        result = await coding_job_github.settle(
            using,
            job,
            result,
            partial(agent.work, receipt, asker),
            partial(agent.artifacts, receipt, asker),
        )
    coding_jobs.observed(database, job_id, result, now=now)
    return result
