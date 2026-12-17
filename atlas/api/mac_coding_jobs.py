"""Coding jobs on the user's Mac, from the engine's end of the device line
(docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md): the Mac's word that a job
ended, taken only from the Device it runs on, kept as the job's end and its run woken with it, as a
cloud computer job's end is (`store.coding_jobs`); the model relay tokens of each job running on a
Mac on the line renewed each pass; a job waiting its turn there read each pass until the Mac says
it started, so its card shows it working; a job whose end the Mac never told by its time limit
taken as ended, its outcome unknown; the pull request a job's end
names kept as its Repository's once GitHub confirms it is the job's (`coding_job_github`), so
GitHub's news of it wakes the job's run (`github_event_wakes`), and one it keeps none for read
through the Mac instead (`mac_pull_requests`); and the card's Stop of a job on
the Mac, asked again of a quiet Mac and then kept owed."""

import logging
import sqlite3
from collections.abc import Callable

from atlas import files_computer
from atlas.api import mac_pull_requests
from atlas.api.contracts.mac_coding_jobs import (
    CodingJobOnTheMac,
    CodingProgressOnTheMac,
    CodingStatusParams,
    CodingStopParams,
)
from atlas.coding_agent_kinds import MAC
from atlas.coding_job_results import Result, from_the_mac
from atlas.connections import coding_job_github
from atlas.connections.reach import Using
from atlas.devices.devices import Devices, NotAnswered, OnTheLine, Refused
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.integrations.errors import ProviderError
from atlas.store import coding_jobs, owed_mac_coding_stops
from atlas.store.coding_jobs import Job

logger = logging.getLogger(__name__)

# The connector coding jobs on the Mac go through: Commands, whose Execution setting approves them.
COMMANDS = "mac_commands"
# How long the Mac has to answer a stop, and how many times the card's Stop asks a Mac that took
# it and went quiet.
STOP_S = 15
STOP_TRIES = 3
# How long the Mac has to say how a waiting job stands; the next pass asks again.
READ_S = 10
_GAVE_UP = "Atlas couldn't read how it ended: the user's {computer} didn't say by its time limit."

type Ended = Callable[[OnTheLine, CodingJobOnTheMac], None]
type Progress = Callable[[OnTheLine, CodingProgressOnTheMac], None]
type ProgressPublish = Callable[[sqlite3.Connection, Job, CodingProgressOnTheMac], None]


def progress_with(devices: Devices, publish: ProgressPublish) -> Progress:
    """Verify the Device owns the coding job before publishing live `coding_job_progress`."""

    def progress(device: OnTheLine, said: CodingProgressOnTheMac) -> None:
        database = devices.database
        job = coding_jobs.find(database, said.job_id)
        if job is None or job.place != MAC or job.device_id != device.device_id:
            logger.warning("%s sent progress for a coding job it doesn't run", device.name)
            return
        publish(database, job, said)

    return progress


def ended_with(devices: Devices) -> Ended:
    """What the device line does with a Mac's word that a coding job ended (`coding_job_ended`):
    kept, from the Device the job runs on only, and its run woken."""

    def ended(device: OnTheLine, said: CodingJobOnTheMac) -> None:
        database = devices.database
        job = coding_jobs.find(database, said.job_id)
        if job is None or job.place != MAC or job.device_id != device.device_id:
            logger.warning("%s told the end of a coding job it doesn't run", device.name)
            return
        result = from_the_mac(
            job.agent, said.model_dump(), cloud_computer=cloud_computer_configured()
        )
        if not result.ended:
            return
        now = devices.now()
        coding_jobs.observed(database, job.job_id, result, now=now)
        coding_jobs.wake(database, now=now)

    return ended


async def follow(
    database: sqlite3.Connection,
    devices: Devices,
    now: float,
    using: Using | None = None,
    *,
    require_github_route: bool = True,
) -> None:
    """Renew the tokens of the jobs running on a Mac on the line, read how each job waiting its
    turn there stands, give up on the jobs whose end
    no Mac told by their time limit, and, with GitHub to ask (`using`), keep each pull request a
    job's end named; then read, through the job's Mac, each pull request it kept no Repository
    for (`mac_pull_requests`). An end whose launching chat turn already completed (a job the user
    allowed on its card) is handed to its chat as any job's is (`chat_wakes`). GitHub or a Mac not
    answering is asked again on a later pass; never raises for one job. The Stops a Mac owes are
    `coding_job_stops`'."""
    coding_jobs.renew_on_the_mac(database, devices.on_line(), now=now)
    for job in coding_jobs.waiting_on_the_mac(database, devices.on_line()):
        await _read_waiting(database, devices, job, now)
    for job_id in coding_jobs.mac_overdue(database, now=now):
        gave_up = Result(
            state="unknown", error=_GAVE_UP.format(computer=files_computer.coding_computer())
        )
        coding_jobs.observed(database, job_id, gave_up, now=now)
    coding_jobs.wake(database, now=now)
    for job in coding_jobs.mac_pull_requests_unchecked(database) if using else []:
        assert using is not None and job.result is not None and job.result.pr_url
        try:
            await coding_job_github.opened_on_the_mac(using, job, job.result.pr_url, now=now)
        except ProviderError:
            continue
        coding_jobs.pr_checked(database, job.job_id, job.result.pr_url)
    await mac_pull_requests.read(database, devices, now, require_route=require_github_route)


async def _read_waiting(
    database: sqlite3.Connection, devices: Devices, job: Job, now: float
) -> None:
    try:
        answered = await devices.ask(
            COMMANDS,
            "coding.status",
            CodingStatusParams(job_id=job.job_id).model_dump(),
            within_s=READ_S,
            device_id=job.device_id,
            changes=False,
            any_switch=True,
        )
    except (NotAnswered, Refused) as error:
        logger.info("coding job %s's Mac didn't say how it stands: %s", job.job_id, error)
        return
    coding_jobs.observed(
        database,
        job.job_id,
        from_the_mac(job.agent, answered.result, cloud_computer=cloud_computer_configured()),
        now=now,
    )


async def stop(database: sqlite3.Connection, devices: Devices, job: Job, now: float) -> str | None:
    """The card's Stop of a job on the Mac, kept as how it ended; else why the Mac couldn't. A
    Mac that took the Stop and went quiet is asked again, up to `STOP_TRIES` times; when it still
    hasn't answered, the Stop is kept owed (`owed_mac_coding_stops`), sent on each upkeep pass
    until that Mac ends the job, and the user is told so."""
    quiet: NotAnswered | None = None
    for _ in range(STOP_TRIES):
        try:
            answered = await devices.ask(
                COMMANDS,
                "coding.stop",
                CodingStopParams(job_id=job.job_id).model_dump(),
                within_s=STOP_S,
                device_id=job.device_id,
                any_switch=True,
            )
        except Refused as error:
            return str(error)
        except NotAnswered as error:
            quiet = error
            if not error.asked:
                break
            continue
        result = from_the_mac(
            job.agent, answered.result, cloud_computer=cloud_computer_configured()
        )
        coding_jobs.observed(database, job.job_id, result, now=now)
        return None
    owed_mac_coding_stops.owe(database, job.job_id)
    return f"{quiet} Atlas stops it when that Mac answers."
