"""GitHub telling Atlas of its changes: the GitHub App's one webhook reaches this profile through
the gateway's shared door, at the route the route broker gave the GitHub connection
(`connections.instant_github`). A delivery is checked by its signature (`X-Hub-Signature-256`,
with the App's webhook secret from the key file) and kept as a receipt, but only from an
installation the user's sign-in reaches and a Repository the user picked; anything else is
received and dropped. GitHub doesn't send a delivery again by itself, so every signed one is
answered 200, used or not.

A receipt on the pull request of one of Atlas's coding jobs brings its run news when CI failed, a
review was submitted or a comment was written there (`github_event_wakes` wakes that run).
Atlas's own doings bring none: the server's push and pull request, and a comment or review made
through the GitHub App itself. Every receipt is also read for the routines whose GitHub
trigger it matches (`github_routines`)."""

import hashlib
import hmac
import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from fastapi import FastAPI, Request

from atlas import config
from atlas.api import callback_body
from atlas.api.contracts.github_events import GitHubEventReceipt
from atlas.api.notice_refusals import note, refuser
from atlas.integrations.github import WEBHOOK_SECRET
from atlas.source_event_route import MOST_BYTES
from atlas.store import coding_job_repositories, coding_jobs, connections, github_events, notices
from atlas.store import github as selections
from atlas.text_security import redact

type Json = dict[str, Any]

# The events kept: what the coding jobs' runs hear of and routines start on.
_KEPT = frozenset(
    {
        "check_run",
        "check_suite",
        "issue_comment",
        "issues",
        "pull_request",
        "pull_request_review",
        "pull_request_review_comment",
        "pull_request_review_thread",
        "push",
    }
)
# How a check ends when CI failed.
_FAILED = frozenset({"failure", "timed_out", "startup_failure"})
# How much of a check's summary, a review or a comment the run is told.
_SAID = 3000
_REVIEWED = {
    "approved": "approved it",
    "changes_requested": "asked for changes",
    "commented": "reviewed it with comments",
}


def add_routes(app: FastAPI, database: sqlite3.Connection, clock: Callable[[], datetime]) -> None:
    @app.post("/events/github/{route}", response_model=GitHubEventReceipt, status_code=200)
    async def receive(route: str, request: Request):
        refused = refuser(database, "github", route, clock)

        def unused(reason: str, detail: str = "") -> GitHubEventReceipt:
            note(
                database,
                "github",
                route,
                reason,
                status=200,
                now=clock().timestamp(),
                detail=detail,
            )
            return GitHubEventReceipt(accepted=False, duplicate=False)

        bound = github_events.at(database, route)
        if bound is None:
            return refused("unknown route", 404, "Unknown event route.")
        routed = request.headers.get("x-atlas-github-connection")
        if routed and routed != bound.connection_id:
            return refused("another connection's route", 403, "Wrong route binding.")
        raw = await callback_body.read(request, MOST_BYTES)
        if raw is None:
            return refused("too large", 413, "Event body too large.")
        secret = config.secret(WEBHOOK_SECRET)
        if not secret:
            return refused("no webhook secret", 503, "GitHub events aren't set up here.")
        expected = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, request.headers.get("x-hub-signature-256", "")):
            return refused("bad signature", 401, "Invalid signature.")
        # Signed by GitHub: whatever follows is received with 200, used or not.
        event = request.headers.get("x-github-event", "")
        if event not in _KEPT:
            return unused("a kind of change Atlas doesn't follow", event[:60])
        delivery = request.headers.get("x-github-delivery", "")
        if not delivery or len(delivery) > 128:
            return unused("no delivery identity")
        try:
            said: object = json.loads(raw)
        except ValueError:
            return unused("not a GitHub event")
        if not isinstance(said, dict):
            return unused("not a GitHub event")
        body = cast(Json, said)
        account = connections.find_connection(database, bound.connection_id)
        if account is None or account.provider != "github":
            return unused("the connection was removed")
        installation = _id(body.get("installation"))
        if installation is None or str(installation) not in bound.installations:
            return unused("another installation of the GitHub App")
        repository = _object(body.get("repository"))
        repository_id = _id(repository)
        if repository_id is None or repository_id not in selections.selected(database, account.id):
            return unused("a Repository the user didn't pick")
        receipt = _receipt(database, account.id, event, delivery, body, repository_id, raw)
        now = clock().timestamp()
        kept = github_events.receive(database, receipt, now=now)
        if kept:
            _pull_request_moved(database, account.id, event, body, repository_id)
        notices.taken(database, "github", now=now)
        return GitHubEventReceipt(accepted=True, duplicate=not kept)


# What a pull_request delivery's action makes the request, for its job's card (its pull
# request's state: draft, open, merged, closed); a closed one is merged when GitHub says so.
_PULL_REQUEST_NOW = {
    "opened": "open",
    "reopened": "open",
    "ready_for_review": "open",
    "converted_to_draft": "draft",
    "closed": "closed",
}


def _pull_request_moved(
    database: sqlite3.Connection, connection_id: str, event: str, body: Json, repository_id: int
) -> None:
    """A coding job's pull request moved (opened, made a draft or ready, merged, closed): its card
    shows it."""
    now_is = _PULL_REQUEST_NOW.get(str(body.get("action") or ""))
    request = _object(body.get("pull_request"))
    number = request.get("number")
    if event != "pull_request" or now_is is None or not isinstance(number, int):
        return
    job_id = coding_job_repositories.with_pull_request(
        database, connection_id, repository_id, number
    )
    if job_id is None:
        return
    merged = now_is == "closed" and request.get("merged") is True
    coding_job_repositories.pull_request_moved(database, job_id, "merged" if merged else now_is)
    coding_jobs.show_again(database, job_id)


def _receipt(
    database: sqlite3.Connection,
    connection_id: str,
    event: str,
    delivery: str,
    body: Json,
    repository_id: int,
    raw: bytes,
) -> github_events.Receipt:
    full_name = str(_object(body.get("repository")).get("full_name") or "")
    action = str(body.get("action") or "")
    numbers = _pull_requests(event, body)
    jobs = (
        (
            number,
            coding_job_repositories.with_pull_request(
                database, connection_id, repository_id, number
            ),
        )
        for number in numbers
    )
    number, job_id = next(
        ((n, job) for n, job in jobs if job), (numbers[0] if numbers else None, None)
    )
    head = _head(event, body)
    told = (
        news(database, job_id, f"{full_name}#{number}", event, action, body, head)
        if job_id is not None
        else None
    )
    return github_events.Receipt(
        connection_id,
        delivery,
        event,
        action[:60],
        repository_id,
        full_name[:200],
        number,
        head,
        raw.decode(errors="replace"),
        job_id if told else None,
        told,
    )


def news(
    database: sqlite3.Connection,
    job_id: str,
    where: str,
    event: str,
    action: str,
    body: Json,
    head: str | None,
) -> str | None:
    """What the run of the coding job whose pull request `where` (owner/name#number) is hears of
    the event, in a delivery's words (`body`, as GitHub sends `event`); None when it brings the run
    nothing. The webhook's deliveries and the reads through the user's Mac
    (`mac_pull_requests`) say it alike."""
    what = _what(database, event, action, body, job_id, head)
    job = coding_jobs.find(database, job_id)
    if what is None or job is None:
        return None
    return (
        f"[GitHub, on the pull request of coding job “{job.title}” (job_id {job_id}, {where}):"
        f" {what}]"
    )


def _what(
    database: sqlite3.Connection,
    event: str,
    action: str,
    body: Json,
    job_id: str,
    head: str | None,
) -> str | None:
    """What happened, in words for the job's run; None when it brings the run nothing: Atlas's own
    push and pull request, a check that passed, or a comment or review the GitHub App made."""
    if event in ("check_run", "check_suite"):
        check = _object(body.get(event))
        conclusion = str(check.get("conclusion") or "")
        if action != "completed" or conclusion not in _FAILED:
            return None
        commit = (head or "")[:7]
        if event == "check_suite":
            if head and github_events.told_of_commit(database, job_id, head):
                return None
            app = str(_object(check.get("app")).get("name") or "its CI")
            return (
                f"CI failed on {commit}: the checks of {app} ended {conclusion}. Read the pull"
                " request's check runs for which failed."
            )
        output = _object(check.get("output"))
        title = _clipped(output.get("title"))
        summary = _clipped(output.get("summary"))
        said = (
            f"CI failed on {commit}: check “{_clipped(check.get('name'), 200)}” ended {conclusion}"
        )
        said += f": {title}" if title else "."
        said += f"\n{summary}" if summary else ""
        link = check.get("html_url")
        return said + (f"\n{link}" if isinstance(link, str) else "")
    if event == "pull_request_review" and action == "submitted":
        review = _object(body.get("review"))
        if _ours(review):
            return None
        how = _REVIEWED.get(str(review.get("state") or "").lower(), "reviewed it")
        words = _clipped(review.get("body"))
        said = f"{_login(review)} {how}" + (f": {words}" if words else ", with no words.")
        return said + _link(review)
    if event == "issue_comment" and action == "created":
        comment = _object(body.get("comment"))
        if _ours(comment):
            return None
        return f"{_login(comment)} commented: {_clipped(comment.get('body'))}" + _link(comment)
    if event == "pull_request_review_comment" and action == "created":
        comment = _object(body.get("comment"))
        if _ours(comment):
            return None
        where = str(comment.get("path") or "a file")
        line = comment.get("line") or comment.get("original_line")
        where += f" line {line}" if isinstance(line, int) else ""
        said = f"{_login(comment)} commented on {where}: {_clipped(comment.get('body'))}"
        return said + _link(comment)
    return None


def _pull_requests(event: str, body: Json) -> list[int]:
    """The pull requests the event is on."""
    if event in ("check_run", "check_suite"):
        found = _object(body.get(event)).get("pull_requests")
        return [
            number
            for each in (cast(list[object], found) if isinstance(found, list) else [])
            if isinstance(number := _object(each).get("number"), int)
        ]
    if event == "issue_comment":
        issue = _object(body.get("issue"))
        number = issue.get("number")
        return [number] if issue.get("pull_request") and isinstance(number, int) else []
    if event.startswith("pull_request"):
        number = _object(body.get("pull_request")).get("number", body.get("number"))
        return [number] if isinstance(number, int) else []
    return []


def _head(event: str, body: Json) -> str | None:
    if event in ("check_run", "check_suite"):
        sha = _object(body.get(event)).get("head_sha")
    elif event == "push":
        sha = body.get("after")
    else:
        sha = _object(_object(body.get("pull_request")).get("head")).get("sha")
    return sha[:64] if isinstance(sha, str) else None


def _ours(said: Json) -> bool:
    """Whether the GitHub App itself made it: Atlas's own comment or review."""
    app = _object(said.get("performed_via_github_app"))
    client = config.secret("GITHUB_APP_CLIENT_ID")
    return bool(app) and bool(client) and app.get("client_id") == client


def _login(said: Json) -> str:
    return _clipped(_object(said.get("user")).get("login"), 100) or "Someone"


def _link(said: Json) -> str:
    link = said.get("html_url")
    return f"\n{link}" if isinstance(link, str) else ""


def _clipped(value: object, most: int = _SAID) -> str:
    return redact(value.strip())[:most] if isinstance(value, str) else ""


def _object(value: object) -> Json:
    return cast(Json, value) if isinstance(value, dict) else {}


def _id(value: object) -> int | None:
    identifier = _object(value).get("id")
    return identifier if isinstance(identifier, int) and not isinstance(identifier, bool) else None
