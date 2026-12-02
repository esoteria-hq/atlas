"""GitHub events start routines. Each kept delivery (`store.github_events`, only from a Repository
the user picked) is read as Grok Bot names its events (`pr-opened`, `ci-failed`, ...) and starts
the run of every routine whose `github` trigger it matches: its account and Repository, one of its
events, and its filters (one pull request, the users it is about, a CI branch). A delivery starts
a routine's run once, its occurrence `github:<delivery id>` (`scheduler.enqueue`), so a delivery
seen again starts nothing more; one the queue can't take yet is looked at again on the next pass.
The run is given the event's own data, labelled as data, never instructions.

A routine on one pull request that watches `pr-merged` or `pr-closed` ends itself as Grok Bot's
does: once the run the pull request's close started (or joined) has ended, it is deleted the way
the Routines page deletes one, its runs kept in its history and the Trail.

A comment or review the GitHub App made itself starts nothing, so Atlas's own writes never start
its routines again."""

import json
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from pydantic import ValidationError

from atlas import config
from atlas.api import routines as rpc_routines
from atlas.api.contracts.routines import (
    GITHUB_CI,
    GITHUB_ENDS,
    GitHubEvent,
    GitHubTrigger,
    RoutineActionParams,
)
from atlas.api.routines import Connection
from atlas.harness.agent import Agent
from atlas.proactive import scheduler
from atlas.store import github_events, routines
from atlas.store.db import transaction
from atlas.text_security import redact

type Json = dict[str, Any]

# What a pull request's action is, as Grok Bot names it; `closed` is merged or closed.
_PULL_REQUEST: dict[str, GitHubEvent] = {
    "opened": "pr-opened",
    "reopened": "pr-opened",
    "synchronize": "pr-pushed",
    "review_requested": "review-requested",
}
_REVIEWED: dict[str, GitHubEvent] = {
    "approved": "review-approved",
    "changes_requested": "review-changes-requested",
    "commented": "review-commented",
}
_THREAD: dict[str, GitHubEvent] = {
    "resolved": "review-thread-resolved",
    "unresolved": "review-thread-unresolved",
}
# How a check suite settles when CI failed (as `api.github_events` reads a failure).
_FAILED = frozenset({"failure", "timed_out", "startup_failure"})
# Who an event is about, for a routine's `user_allowlist`: its pull request's author, its actor
# (who reviewed, commented or assigned), or either; CI is never narrowed by user.
_BY_AUTHOR = frozenset(
    {"pr-opened", "pr-pushed", "pr-merged", "pr-closed", "pr-comment", "inline-review-comment"}
)
_BY_ACTOR = frozenset({"issue-assigned"})
# How much of a comment's or review's words a run is given.
_WORDS = 3000


@dataclass(frozen=True)
class Happened:
    """A kept delivery as a routine's trigger reads it."""

    event: GitHubEvent
    pull_requests: tuple[int, ...]
    author: str | None
    actor: str | None
    branch: str | None
    # What the run is given of it: the event's own data, bounded.
    said: Json


def start(agent: Agent, database: sqlite3.Connection, now: float) -> None:
    """Start the runs each kept delivery's routines owe it, once each."""
    watching = [
        (routine, trigger)
        for routine in routines.list_routines(database)
        if (trigger := _trigger(routine)) is not None
    ]
    for kept in github_events.for_routines(database):
        happened = read(kept)
        full = False
        with transaction(database):
            for routine, trigger in watching:
                if (
                    happened is None
                    or routine.created_at > kept.received_at
                    or not matches(trigger, kept, happened)
                ):
                    continue
                admitted = scheduler.enqueue(
                    agent,
                    database,
                    routine,
                    now,
                    occurrence=github_events.OCCURRENCE + kept.delivery_id,
                    payload={"github_event": happened.said},
                )
                full = full or admitted.status == "saturated"
            if not full:
                github_events.routines_looked_for(database, kept.id, now=now)


async def end(connection: Connection) -> None:
    """Delete each routine on one pull request whose run that pull request's close started has
    ended: Grok Bot's babysitting routine, done once its pull request is merged or closed."""
    database = connection.database
    for routine_id, delivery in github_events.ended_by(database):
        routine = routines.find(database, routine_id)
        trigger = _trigger(routine) if routine else None
        kept = github_events.delivered(database, delivery)
        happened = read(kept) if kept else None
        if (
            trigger is not None
            and trigger.pr is not None
            and kept is not None
            and happened is not None
            and happened.event in GITHUB_ENDS
            and matches(trigger, kept, happened)
        ):
            await rpc_routines.delete(connection, RoutineActionParams(routine_id=routine_id))
        github_events.ended(
            database, routine_id, delivery, now=connection.accounts.clock().timestamp()
        )


# How often the engine looks at GitHub's deliveries again, in seconds (`own_work`'s `Every`).
LOOK_EVERY = 1.0


async def look(agent: Agent, connection: Connection, clock: Callable[[], datetime]) -> None:
    """One look of the engine's: start what each delivery owes, then end the routines it
    finished."""
    start(agent, connection.database, clock().timestamp())
    await end(connection)


def matches(trigger: GitHubTrigger, kept: github_events.Kept, happened: Happened) -> bool:
    """Whether the delivery is one the trigger waits for: its account and Repository, one of its
    events, on its pull request, about one of its users, on its CI branch."""
    if (
        trigger.connection_id != kept.connection_id
        or trigger.repository_id != kept.repository_id
        or happened.event not in trigger.events
        or (trigger.pr is not None and trigger.pr not in happened.pull_requests)
    ):
        return False
    if happened.event in GITHUB_CI:
        return trigger.pr is not None or trigger.ci_branch == happened.branch
    if not trigger.user_allowlist:
        return True
    allowed = {login.lower() for login in trigger.user_allowlist}
    if happened.event in _BY_AUTHOR:
        about = [happened.author]
    elif happened.event in _BY_ACTOR:
        about = [happened.actor]
    else:
        about = [happened.actor, happened.author]
    return any(login is not None and login.lower() in allowed for login in about)


def read(kept: github_events.Kept) -> Happened | None:
    """The delivery as Grok Bot names its events; None for one no routine starts on (a kind
    Grok Bot doesn't name, or the GitHub App's own comment or review)."""
    try:
        said: object = json.loads(kept.payload)
    except ValueError:
        return None
    body = _object(said)
    event, action = kept.event, kept.action
    pull = _object(body.get("pull_request"))
    number = pull.get("number", body.get("number"))
    numbers = (number,) if isinstance(number, int) else ()
    author, actor = _login(pull), _login(_object(body.get("sender")))
    happened: GitHubEvent | None = None
    words: Json = {}
    branch = None
    if event == "pull_request":
        happened = (
            ("pr-merged" if pull.get("merged") else "pr-closed")
            if action == "closed"
            else _PULL_REQUEST.get(action)
        )
    elif event == "pull_request_review" and action == "submitted":
        review = _object(body.get("review"))
        if _ours(review):
            return None
        happened = _REVIEWED.get(str(review.get("state") or "").lower())
        actor = _login(review) or actor
        words = {"words": _clipped(review.get("body")), "link": review.get("html_url")}
    elif event == "pull_request_review_thread":
        happened = _THREAD.get(action)
    elif event == "pull_request_review_comment" and action == "created":
        comment = _object(body.get("comment"))
        if _ours(comment):
            return None
        happened, actor = "inline-review-comment", _login(comment) or actor
        words = {
            "words": _clipped(comment.get("body")),
            "path": comment.get("path"),
            "line": comment.get("line") or comment.get("original_line"),
            "link": comment.get("html_url"),
        }
    elif event == "issue_comment" and action == "created":
        issue, comment = _object(body.get("issue")), _object(body.get("comment"))
        if not issue.get("pull_request") or _ours(comment):
            return None
        number = issue.get("number")
        numbers = (number,) if isinstance(number, int) else ()
        happened, author, actor = "pr-comment", _login(issue), _login(comment) or actor
        words = {"words": _clipped(comment.get("body")), "link": comment.get("html_url")}
    elif event == "issues" and action == "assigned":
        issue = _object(body.get("issue"))
        happened, author = "issue-assigned", _login(issue)
        words = {
            "issue": issue.get("number"),
            "title": _clipped(issue.get("title"), 300),
            "assignee": _login(_object(body.get("assignee"))),
        }
    elif event == "check_suite" and action == "completed":
        check = _object(body.get(event))
        conclusion = str(check.get("conclusion") or "")
        happened = (
            "ci-passed"
            if conclusion == "success"
            else "ci-failed"
            if conclusion in _FAILED
            else None
        )
        found = check.get("pull_requests")
        numbers = tuple(
            each
            for item in (cast(list[object], found) if isinstance(found, list) else [])
            if isinstance(each := _object(item).get("number"), int)
        )
        branch = check.get("head_branch") if isinstance(check.get("head_branch"), str) else None
        words = {
            "checks": _clipped(_object(check.get("app")).get("name"), 200),
            "conclusion": conclusion,
            "branch": branch,
            "commit": check.get("head_sha"),
        }
    if happened is None:
        return None
    data = {
        "event": happened,
        "repo": kept.full_name,
        "pull_request": numbers[0] if numbers else None,
        "title": _clipped(pull.get("title"), 300) or None,
        "url": pull.get("html_url"),
        "by": actor,
        **words,
    }
    shown = {key: value for key, value in data.items() if value not in (None, "")}
    return Happened(happened, numbers, author, actor, branch, shown)


def _trigger(routine: routines.Routine) -> GitHubTrigger | None:
    saved = json.loads(routine.trigger_json)
    if saved.get("kind") != "github":
        return None
    try:
        return GitHubTrigger.model_validate(saved)
    except ValidationError:
        return None


def _ours(said: Json) -> bool:
    """Whether the GitHub App itself made it: Atlas's own comment or review."""
    app = _object(said.get("performed_via_github_app"))
    client = config.secret("GITHUB_APP_CLIENT_ID")
    return bool(app) and bool(client) and app.get("client_id") == client


def _login(said: Json) -> str | None:
    login = _object(said.get("user")).get("login", said.get("login"))
    return login[:100] if isinstance(login, str) and login else None


def _clipped(value: object, most: int = _WORDS) -> str:
    return redact(value.strip())[:most] if isinstance(value, str) else ""


def _object(value: object) -> Json:
    return cast(Json, value) if isinstance(value, dict) else {}
