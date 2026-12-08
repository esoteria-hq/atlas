"""GitHub's news of a coding job's pull request on the user's Mac that no webhook brings: one the
user's own `gh` opened in a Repository the user didn't pick for Atlas (or where the GitHub App isn't
installed), so the server keeps no Repository for it (`coding_job_github.opened_on_the_mac`). Each
upkeep pass (`mac_coding_jobs.follow`) asks the job's Mac, while it is on the line, at most every
`READ_EVERY_S`, to read the pull request with that `gh` (`coding.pull_request`). Each comment,
review, comment on a line and failed check is kept once as a receipt like a webhook's delivery
(`store.github_events`, with no connection), in the webhook's words (`github_events.news`), and
`github_event_wakes` tells it to the job's run as it tells the webhook's. The first read of a pull
request keeps what is already there from before the job's end (by GitHub's time, less
`SKEW_S`), or with no time, with no news, so only what happens after the end wakes anything: CI
failing in the minutes before that read is told. A
merged or closed pull request, or a job the Mac no longer has, is asked no more, and the job's card
shows how it stands; a Mac that doesn't answer, or can't read it now, is asked next time."""

import json
import logging
import re
import sqlite3

from pydantic import ValidationError

from atlas.api import github_events as delivered
from atlas.api.contracts.mac_coding_jobs import (
    CodingPullRequestParams,
    CodingPullRequestResult,
    PullRequestComment,
    PullRequestFailedCheck,
    PullRequestItem,
    PullRequestReview,
    PullRequestReviewComment,
)
from atlas.devices.devices import Devices, NotAnswered, Refused
from atlas.store import coding_jobs, github_events, mac_pull_request_reads
from atlas.store.coding_jobs import Job
from atlas.store.db import transaction
from atlas.tools.mac_commands import CONNECTOR as COMMANDS

logger = logging.getLogger(__name__)

# How often one pull request is read, in seconds: a reviewer's comment or a failed check reaches
# the chat within about one CI run's wait, and each read is two of the user's GitHub requests
# through gh (its pull request view, and its comments on lines), so even twenty open pull requests
# take under a sixth of the 5,000 an hour GitHub allows the user.
READ_EVERY_S = 180.0
# How long the Mac has to answer: gh's two requests to GitHub.
READ_S = 30.0
# How far GitHub's clock and the engine's may disagree: an item dated up to this long before the
# job's end, as the engine kept it, is still told on the first read.
SKEW_S = 120.0
_PULL_REQUEST = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)/?")

type Delivered = tuple[str, str, delivered.Json, str | None]


async def read(
    database: sqlite3.Connection,
    devices: Devices,
    now: float,
    *,
    require_route: bool = True,
) -> None:
    """Read each pull request due whose job's Mac is on the line; never raises for one job."""
    on_line = devices.on_line()
    for due in mac_pull_request_reads.due(
        database, now=now, every=READ_EVERY_S, require_route=require_route
    ):
        job = coding_jobs.find(database, due.job_id)
        found = _PULL_REQUEST.fullmatch(due.url.strip())
        if job is None or job.device_id not in on_line or found is None:
            continue
        await _read(database, devices, job, due, (found[1], int(found[2])), now)


async def _read(
    database: sqlite3.Connection,
    devices: Devices,
    job: Job,
    due: mac_pull_request_reads.Due,
    pull_request: tuple[str, int],
    now: float,
) -> None:
    """Ask the job's Mac to read its pull request (owner/name and number), and keep each thing on
    it once."""
    first = mac_pull_request_reads.asked(database, job.job_id, due.url, now=now)
    try:
        answered = await devices.ask(
            COMMANDS,
            "coding.pull_request",
            CodingPullRequestParams(job_id=job.job_id).model_dump(),
            within_s=READ_S,
            device_id=job.device_id,
            changes=False,
        )
        said = CodingPullRequestResult.model_validate(answered.result)
    except Refused as error:
        if error.code == "not_found":
            mac_pull_request_reads.gone(database, job.job_id)
        logger.info("coding job %s's Mac didn't read its pull request: %s", job.job_id, error)
        return
    except (NotAnswered, ValidationError) as error:
        logger.info("coding job %s's Mac didn't read its pull request: %s", job.job_id, error)
        return
    full_name, number = pull_request
    where = f"{full_name}#{number}"
    with transaction(database):
        for item in said.items:
            event, action, body, head = _as_delivered(item)
            seen = first and _before(item, due.ended_at)
            told = (
                None
                if seen
                else delivered.news(database, job.job_id, where, event, action, body, head)
            )
            receipt = github_events.Receipt(
                None,
                f"mac:{job.job_id}:{item.kind}:{item.id}",
                event,
                action,
                None,
                full_name,
                number,
                head,
                json.dumps(item.model_dump(mode="json")),
                job.job_id if told else None,
                told,
            )
            github_events.receive(database, receipt, now=now)
        moved = mac_pull_request_reads.read(database, job.job_id, said.state, now=now)
    if moved:
        coding_jobs.show_again(database, job.job_id)


def _before(item: PullRequestItem, ended_at: float | None) -> bool:
    """Whether the item was already there when the job ended, as a first read takes it: dated
    before its end, less `SKEW_S`; one with no time, or a job with no end time, counts as there."""
    if item.at is None or ended_at is None:
        return True
    return item.at.timestamp() < ended_at - SKEW_S


def _as_delivered(item: PullRequestItem) -> Delivered:
    """The item as GitHub's webhook would have delivered it: its event, action, the parts of its
    body the news reads, and the commit a check ran on."""
    match item:
        case PullRequestComment():
            comment = {"user": {"login": item.login}, "body": item.body, "html_url": item.url}
            return "issue_comment", "created", {"comment": comment}, None
        case PullRequestReview():
            review = {
                "user": {"login": item.login},
                "state": item.state,
                "body": item.body,
                "html_url": item.url,
            }
            return "pull_request_review", "submitted", {"review": review}, None
        case PullRequestReviewComment():
            comment = {
                "user": {"login": item.login},
                "path": item.path,
                "line": item.line,
                "body": item.body,
                "html_url": item.url,
            }
            return "pull_request_review_comment", "created", {"comment": comment}, None
        case PullRequestFailedCheck():
            check = {
                "name": item.name,
                "conclusion": item.conclusion,
                "head_sha": item.head_sha,
                "html_url": item.url,
            }
            return "check_run", "completed", {"check_run": check}, item.head_sha
