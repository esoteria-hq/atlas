"""Incremental GitHub polling fallback when no active webhook route delivers events."""

import re
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import quote, urlencode

from atlas.api import source_authority
from atlas.connections import github as github_client
from atlas.connections.reach import Reach
from atlas.integrations.errors import ProviderError
from atlas.store import (
    github as selections,
)
from atlas.store import (
    github_events,
    observations,
    passed_over,
    source_positions,
    source_wakes,
)
from atlas.store.db import transaction
from atlas.text_security import redact

type Json = dict[str, Any]

UNTOLD_ROUTE = "untold:github"
UNTOLD_KEY = "github:untold"
READ_UNTOLD_GITHUB_EVERY = 240.0
MAX_PER_PASS = 15
_MAX_FALLBACK_REPOS = 5
_EXCERPT = 1500
_GITHUB_SOURCE_NAME: str = "github.event"
GITHUB_SOURCE: observations.ObservationSource = cast(
    observations.ObservationSource, _GITHUB_SOURCE_NAME
)
_SUBJECT_API_RE = re.compile(
    r"^https://api\.github\.com/repos/(?P<repo>[^/]+/[^/]+)/(?P<kind>pulls|issues)/(?P<number>\d+)$"
)


async def collect(original: Reach) -> None:
    """Poll participating GitHub notifications (or selected repos on 403) without webhooks."""
    account = original.connection
    if account.provider != "github" or account.state != "connected":
        return
    database, now = original.using.database, original.now()
    routed = github_events.route_of(database, account.id)
    if routed is not None and routed.installations:
        return
    position = source_positions.find(database, account.id, UNTOLD_KEY)
    if (
        position
        and position.next_at > now
        and not source_wakes.due(database, account.id, UNTOLD_KEY)
    ):
        return
    if position is None:
        with transaction(database):
            passed_over.first_read(database, account.id, "github", "github", UNTOLD_ROUTE, now=now)
            source_positions.save(
                database,
                account.id,
                UNTOLD_KEY,
                str(now),
                None,
                now,
                again_at=now + READ_UNTOLD_GITHUB_EVERY,
            )
            source_wakes.finish(
                database,
                account.id,
                UNTOLD_KEY,
                source_wakes.read(database, account.id, UNTOLD_KEY),
                now,
            )
        return

    def still(connection_id: str = account.id) -> bool:
        current = github_events.route_of(database, connection_id)
        return current is None or not current.installations

    reach, authorize = source_authority.guarded(
        original.using,
        account.id,
        observations.grants_of(account),
        still,
        "The GitHub coverage changed.",
    )
    if reach is None:
        return
    try:
        await _poll(reach, position)
        authorize()
    except ProviderError as error:
        source_positions.problem(database, account.id, UNTOLD_KEY, str(error), now)


async def _poll(reach: Reach, position: source_positions.Position) -> None:
    database, now = reach.using.database, reach.now()
    generation = source_wakes.read(database, reach.connection.id, UNTOLD_KEY)
    since_ts = _since_timestamp(position.marker, now)
    query = urlencode({"participating": "true", "since": _iso(since_ts), "per_page": "30"})
    try:
        raw: object = await github_client.request(reach, "GET", f"/notifications?{query}")
    except ProviderError as error:
        if error.kind != "not_allowed":
            raise
        if not source_authority.permits(reach):
            return
        newest_ts = await _poll_selected_repos(reach, since_ts)
    else:
        if not source_authority.permits(reach):
            return
        newest_ts = _emit_notifications(reach, raw, since_ts, now)
    if not source_authority.permits(reach):
        return
    next_marker = str(max(since_ts, newest_ts))
    with transaction(database):
        source_positions.save(
            database,
            reach.connection.id,
            UNTOLD_KEY,
            next_marker,
            None,
            now,
            again_at=now + READ_UNTOLD_GITHUB_EVERY,
        )
        source_wakes.finish(database, reach.connection.id, UNTOLD_KEY, generation, now)


def _emit_notifications(reach: Reach, raw: object, since_ts: float, now: float) -> float:
    if not isinstance(raw, list):
        return since_ts
    database = reach.using.database
    eligible: list[tuple[float, Json]] = []
    for item in cast(list[object], raw):
        entry = _object(item)
        updated_ts = _parse_iso(entry.get("updated_at"))
        if not entry.get("id") or updated_ts is None or updated_ts <= since_ts:
            continue
        eligible.append((updated_ts, entry))
    eligible.sort(key=lambda pair: pair[0])
    newest_ts = since_ts
    grants = observations.grants_of(reach.connection)
    for updated_ts, entry in eligible[:MAX_PER_PASS]:
        observation = _notification_observation(reach.connection.id, grants, entry, updated_ts)
        observations.receive(database, observation, now)
        newest_ts = max(newest_ts, updated_ts)
    return newest_ts


def _notification_observation(
    connection_id: str, grants: str, entry: Json, updated_ts: float
) -> observations.Observation:
    notif_id = str(entry.get("id") or "")
    updated_at = str(entry.get("updated_at") or "")
    repo = _object(entry.get("repository"))
    repo_full_name = str(repo.get("full_name") or "")[:200]
    subject = _object(entry.get("subject"))
    subject_type = str(subject.get("type") or "")[:60]
    title = _clipped(subject.get("title"), 300)
    reason = str(entry.get("reason") or "")[:60]
    number, url = _subject_link(subject.get("url"), repo.get("html_url"))
    if repo_full_name and number is not None:
        resource = f"{repo_full_name}#{number}"
    elif repo_full_name:
        resource = f"{repo_full_name}:notif:{notif_id}"
    else:
        resource = f"github:notif:{notif_id}"
    context: dict[str, object] = {
        "repo": repo_full_name,
        "event": "notification",
        "reason": reason,
        "subject_type": subject_type,
        "title": title,
        "url": url[:500],
        "updated_at": updated_at,
        "route": UNTOLD_ROUTE,
        "account_grants": grants,
        "transport": "untold_poll",
    }
    if number is not None:
        context["number"] = number
    return observations.Observation(
        source=GITHUB_SOURCE,
        connection_id=connection_id,
        resource=resource,
        version=f"notif:{notif_id}:{updated_at}",
        occurred_at=updated_ts,
        context=context,
    )


async def _poll_selected_repos(reach: Reach, since_ts: float) -> float:
    repos = await _selected_repo_names(reach)
    if not repos or not source_authority.permits(reach):
        return since_ts
    candidates = await _collect_repo_candidates(reach, repos, since_ts)
    if not source_authority.permits(reach):
        return since_ts
    return _emit_repo_candidates(reach, candidates, since_ts)


async def _selected_repo_names(reach: Reach) -> list[str]:
    selected_ids = selections.selected(reach.using.database, reach.connection.id)
    if not selected_ids:
        return []
    try:
        available = await github_client.available(reach)
    except ProviderError as error:
        if error.kind == "not_allowed":
            return []
        raise
    by_id = {
        repo_id: str(repo["full_name"])
        for repo in available
        if isinstance(repo_id := repo.get("id"), int) and isinstance(repo.get("full_name"), str)
    }
    return [by_id[repo_id] for repo_id in selected_ids if repo_id in by_id][:_MAX_FALLBACK_REPOS]


async def _collect_repo_candidates(
    reach: Reach, repos: list[str], since_ts: float
) -> list[tuple[float, str, Json]]:
    query = urlencode(
        {
            "state": "all",
            "sort": "updated",
            "direction": "desc",
            "since": _iso(since_ts),
            "per_page": "10",
        }
    )
    candidates: list[tuple[float, str, Json]] = []
    for full_name in repos:
        if not source_authority.permits(reach):
            return []
        for raw_item in await _fetch_repo_issues(reach, full_name, query):
            entry = _object(raw_item)
            updated_ts = _parse_iso(entry.get("updated_at"))
            if updated_ts is None or updated_ts <= since_ts:
                continue
            if _self_created_without_updates(entry, reach):
                continue
            candidates.append((updated_ts, full_name, entry))
    return candidates


async def _fetch_repo_issues(reach: Reach, full_name: str, query: str) -> list[object]:
    path = f"/repos/{quote(full_name, safe='/')}/issues?{query}"
    try:
        items: object = await github_client.request(reach, "GET", path)
    except ProviderError as error:
        if error.kind in {"not_allowed", "not_found"}:
            return []
        raise
    return cast(list[object], items) if isinstance(items, list) else []


def _emit_repo_candidates(
    reach: Reach, candidates: list[tuple[float, str, Json]], since_ts: float
) -> float:
    database, now = reach.using.database, reach.now()
    candidates.sort(key=lambda item: item[0])
    newest_ts = since_ts
    grants = observations.grants_of(reach.connection)
    for updated_ts, full_name, entry in candidates[:MAX_PER_PASS]:
        observation = _repo_issue_observation(
            reach.connection.id, grants, full_name, entry, updated_ts
        )
        observations.receive(database, observation, now)
        newest_ts = max(newest_ts, updated_ts)
    return newest_ts


def _repo_issue_observation(
    connection_id: str, grants: str, full_name: str, entry: Json, updated_ts: float
) -> observations.Observation:
    is_pr = "pull_request" in entry
    raw_number = entry.get("number")
    number = (
        raw_number if isinstance(raw_number, int) and not isinstance(raw_number, bool) else None
    )
    item_id = str(entry.get("id") or number or "")
    updated_at = str(entry.get("updated_at") or "")
    resource = f"{full_name}#{number}" if number is not None else f"{full_name}:issue:{item_id}"
    return observations.Observation(
        source=GITHUB_SOURCE,
        connection_id=connection_id,
        resource=resource,
        version=f"repo:{item_id}:{updated_at}",
        occurred_at=updated_ts,
        context={
            "repo": full_name[:200],
            "event": "pull_request" if is_pr else "issues",
            "action": str(entry.get("state") or "updated")[:60],
            "subject_type": "PullRequest" if is_pr else "Issue",
            "number": number,
            "title": _clipped(entry.get("title"), 300),
            "url": str(entry.get("html_url") or "")[:500],
            "sender": _clipped(_object(entry.get("user")).get("login"), 100),
            "body_excerpt": _clipped(entry.get("body"), _EXCERPT),
            "updated_at": updated_at,
            "route": UNTOLD_ROUTE,
            "account_grants": grants,
            "transport": "untold_poll",
        },
    )


def _self_created_without_updates(entry: Json, reach: Reach) -> bool:
    if entry.get("created_at") != entry.get("updated_at"):
        return False
    user = _object(entry.get("user"))
    user_id = user.get("id")
    if (
        reach.connection.member_id
        and isinstance(user_id, int)
        and not isinstance(user_id, bool)
        and str(user_id) == reach.connection.member_id
    ):
        return True
    login = user.get("login")
    return (
        bool(reach.connection.address)
        and isinstance(login, str)
        and login.lower() == reach.connection.address.lower()
    )


def _subject_link(subject_url: object, repo_url: object) -> tuple[int | None, str]:
    if isinstance(subject_url, str) and subject_url:
        matched = _SUBJECT_API_RE.match(subject_url)
        if matched:
            kind = "pull" if matched.group("kind") == "pulls" else "issues"
            number = int(matched.group("number"))
            return number, f"https://github.com/{matched.group('repo')}/{kind}/{number}"
        return None, subject_url
    return None, repo_url if isinstance(repo_url, str) else ""


def _since_timestamp(marker: str | None, fallback: float) -> float:
    if not marker:
        return fallback
    try:
        return float(marker)
    except ValueError:
        return fallback


def _iso(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value: object) -> float | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


def _clipped(value: object, most: int) -> str:
    return redact(value.strip())[:most] if isinstance(value, str) else ""


def _object(value: object) -> Json:
    return cast(Json, value) if isinstance(value, dict) else {}
