"""GitHub telling Atlas of its changes: the GitHub App's one webhook reaches this profile through
the gateway's shared door, at the route the route broker gave the GitHub connection
(`connections.instant_github`)."""

import hashlib
import hmac
import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from fastapi import FastAPI, Request
from pydantic import ValidationError

from atlas import config
from atlas.api import callback_body, github_routines
from atlas.api.contracts.github_events import GitHubEventReceipt
from atlas.api.contracts.routines import GitHubTrigger
from atlas.api.notice_refusals import note, refuser
from atlas.integrations.github import WEBHOOK_SECRET
from atlas.source_event_route import MOST_BYTES
from atlas.store import (
    coding_job_repositories,
    coding_jobs,
    connections,
    github_events,
    notices,
    observations,
    routines,
)
from atlas.store import github as selections
from atlas.text_security import redact

type Json = dict[str, Any]

_GITHUB_SOURCE_NAME: str = "github.event"
GITHUB_SOURCE: observations.ObservationSource = cast(
    observations.ObservationSource, _GITHUB_SOURCE_NAME
)
_EXCERPT = 1500
_PULL_REQUEST_ACTIONS = frozenset(
    {"opened", "reopened", "ready_for_review", "review_requested", "closed"}
)
_ISSUE_ACTIONS = frozenset({"opened", "reopened", "assigned"})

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
_FAILED = frozenset({"failure", "timed_out", "startup_failure"})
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
                status=notices.UNUSED,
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
        # GitHub never redelivers on its own, so every signed delivery is answered 200, used or not.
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
        delivered = _Delivery(account, bound, route, event, delivery, repository_id, body, raw)
        receipt, coding_job_id = _receipt(database, delivered)
        now = clock().timestamp()
        kept = github_events.receive(database, receipt, now=now)
        if kept:
            _pull_request_moved(database, account.id, event, body, repository_id)
            if receipt.job_id is None and coding_job_id is None:
                _emit_observation(database, delivered, receipt, now)
        notices.taken(database, "github", now=now)
        return GitHubEventReceipt(accepted=True, duplicate=not kept)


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


@dataclass(frozen=True)
class _Delivery:
    account: connections.Connection
    bound: github_events.Route
    route: str
    event: str
    delivery: str
    repository_id: int
    body: Json
    raw: bytes


def _receipt(
    database: sqlite3.Connection, delivered: _Delivery
) -> tuple[github_events.Receipt, str | None]:
    body = delivered.body
    full_name = str(_object(body.get("repository")).get("full_name") or "")
    action = str(body.get("action") or "")
    numbers = _pull_requests(delivered.event, body)
    jobs = (
        (
            number,
            coding_job_repositories.with_pull_request(
                database, delivered.account.id, delivered.repository_id, number
            ),
        )
        for number in numbers
    )
    number, job_id = next(
        ((n, job) for n, job in jobs if job), (numbers[0] if numbers else None, None)
    )
    head = _head(delivered.event, body)
    told = (
        news(database, job_id, f"{full_name}#{number}", delivered.event, action, body, head)
        if job_id is not None
        else None
    )
    return (
        github_events.Receipt(
            delivered.account.id,
            delivered.delivery,
            delivered.event,
            action[:60],
            delivered.repository_id,
            full_name[:200],
            number,
            head,
            delivered.raw.decode(errors="replace"),
            job_id if told else None,
            told,
        ),
        job_id,
    )


type _Actionable = tuple[int | None, str, str, str, str, str]


def _emit_observation(
    database: sqlite3.Connection,
    delivered: _Delivery,
    receipt: github_events.Receipt,
    now: float,
) -> None:
    if _self_authored(delivered.body, delivered.bound, delivered.account) or _owned_by_routine(
        database, receipt, now
    ):
        return
    details = _actionable_details(receipt.event, receipt.action, delivered.body)
    if details is None:
        return
    number, title, url, sender, body_excerpt, conclusion = details
    full_name = receipt.full_name
    resource = f"{full_name}#{number}" if number else f"{full_name}:{receipt.event}"
    observation = observations.Observation(
        source=GITHUB_SOURCE,
        connection_id=delivered.account.id,
        resource=resource,
        version=receipt.delivery_id,
        occurred_at=now,
        context={
            "repo": full_name,
            "event": receipt.event,
            "action": receipt.action,
            "number": number,
            "title": title,
            "url": url[:500],
            "sender": sender,
            "body_excerpt": body_excerpt,
            "conclusion": conclusion,
            "route": delivered.route,
            "account_grants": observations.grants_of(delivered.account),
            "transport": "webhook",
        },
    )
    observations.receive(database, observation, now)


def _self_authored(body: Json, bound: github_events.Route, account: connections.Connection) -> bool:
    sender = _object(body.get("sender"))
    sender_id = _id(sender)
    if bound.user_id and sender_id is not None and str(sender_id) == bound.user_id:
        return True
    sender_login = sender.get("login")
    return (
        bool(account.address)
        and isinstance(sender_login, str)
        and sender_login.lower() == account.address.lower()
    )


def _owned_by_routine(
    database: sqlite3.Connection, receipt: github_events.Receipt, now: float
) -> bool:
    kept = github_events.Kept(
        id="",
        connection_id=receipt.connection_id,
        delivery_id=receipt.delivery_id,
        event=receipt.event,
        action=receipt.action,
        repository_id=receipt.repository_id,
        full_name=receipt.full_name,
        payload=receipt.payload,
        received_at=now,
    )
    happened = github_routines.read(kept)
    if happened is None:
        return False
    for routine in routines.list_routines(database):
        if routine.created_at > now:
            continue
        saved = json.loads(routine.trigger_json)
        if saved.get("kind") != "github":
            continue
        try:
            trigger = GitHubTrigger.model_validate(saved)
        except ValidationError:
            continue
        if github_routines.matches(trigger, kept, happened):
            return True
    return False


def _actionable_details(event: str, action: str, body: Json) -> _Actionable | None:
    if event == "pull_request":
        return _pull_request_details(action, body)
    if event == "pull_request_review":
        return _review_details(action, body)
    if event in ("pull_request_review_comment", "issue_comment"):
        return _comment_details(event, action, body)
    if event == "issues":
        return _issue_details(action, body)
    if event in ("check_run", "check_suite"):
        return _check_details(event, action, body)
    return None


def _pull_request_details(action: str, body: Json) -> _Actionable | None:
    if action not in _PULL_REQUEST_ACTIONS:
        return None
    pr = _object(body.get("pull_request"))
    number = _int(pr.get("number")) or _int(body.get("number"))
    conclusion = "merged" if action == "closed" and pr.get("merged") is True else ""
    return (
        number,
        _clipped(pr.get("title"), 300),
        _url(pr.get("html_url")),
        _sender_login(body, pr),
        _clipped(pr.get("body"), _EXCERPT),
        conclusion,
    )


def _review_details(action: str, body: Json) -> _Actionable | None:
    review = _object(body.get("review"))
    if action != "submitted" or _ours(review):
        return None
    pr = _object(body.get("pull_request"))
    return (
        _int(pr.get("number")),
        _clipped(pr.get("title"), 300),
        _url(review.get("html_url")) or _url(pr.get("html_url")),
        _sender_login(body, review),
        _clipped(review.get("body"), _EXCERPT),
        _clipped(review.get("state"), 60).lower(),
    )


def _comment_details(event: str, action: str, body: Json) -> _Actionable | None:
    comment = _object(body.get("comment"))
    if action != "created" or _ours(comment):
        return None
    key = "pull_request" if event == "pull_request_review_comment" else "issue"
    parent = _object(body.get(key))
    return (
        _int(parent.get("number")),
        _clipped(parent.get("title"), 300),
        _url(comment.get("html_url")) or _url(parent.get("html_url")),
        _sender_login(body, comment),
        _clipped(comment.get("body"), _EXCERPT),
        "",
    )


def _issue_details(action: str, body: Json) -> _Actionable | None:
    if action not in _ISSUE_ACTIONS:
        return None
    issue = _object(body.get("issue"))
    return (
        _int(issue.get("number")),
        _clipped(issue.get("title"), 300),
        _url(issue.get("html_url")),
        _sender_login(body, issue),
        _clipped(issue.get("body"), _EXCERPT),
        "",
    )


def _check_details(event: str, action: str, body: Json) -> _Actionable | None:
    check = _object(body.get(event))
    conclusion = str(check.get("conclusion") or "")
    if action not in ("", "completed") or conclusion not in _FAILED:
        return None
    prs = _pull_requests(event, body)
    output = _object(check.get("output"))
    title = _clipped(
        check.get("name") or _object(check.get("app")).get("name") or output.get("title"), 300
    )
    return (
        prs[0] if prs else None,
        title,
        _url(check.get("html_url")),
        _sender_login(body, check),
        _clipped(output.get("summary") or output.get("title"), _EXCERPT),
        conclusion[:60],
    )


def _sender_login(body: Json, fallback: Json) -> str:
    login = _clipped(_object(body.get("sender")).get("login"), 100)
    if login:
        return login
    return _clipped(_object(fallback.get("user")).get("login"), 100)


def _url(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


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
