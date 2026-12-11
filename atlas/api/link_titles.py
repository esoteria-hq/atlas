"""Resolve private Notion, GitHub, and Slack link titles for chat messages."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, quote, urlsplit
from uuid import UUID

import httpx

from atlas.api.contracts.link_titles import (
    LinkTitle,
    LinkTitleSource,
    LinkTitlesParams,
    LinkTitlesResult,
)
from atlas.api.method_answers import rpc
from atlas.connections import github, slack_conversations
from atlas.connections.reach import Reach, Using, reachable
from atlas.connections.slack_directory import Directory
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object
from atlas.integrations.slack_web import is_channel_id, message_link
from atlas.store import github as github_store

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_LOOKUP_TIMEOUT_SECONDS = 15.0
_CACHE_TTL_SECONDS = 300.0
_CACHE_MAX = 500
_SNIPPET_LIMIT = 80

_NOTION_HEX32 = re.compile(r"(?:^|-)([0-9a-fA-F]{32})$")
_NOTION_UUID = re.compile(
    r"(?:^|-)([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})$"
)
_GITHUB_ISSUE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/(?:issues|pull)/(\d+)/?$")
_SLACK_CHANNEL = re.compile(r"^/archives/([CGD][A-Z0-9]{2,})/?$")


@dataclass(frozen=True)
class _NotionTarget:
    url: str
    page_id: str


@dataclass(frozen=True)
class _GitHubTarget:
    url: str
    owner: str
    repo: str
    number: str


@dataclass(frozen=True)
class _SlackTarget:
    url: str
    host: str
    channel_id: str
    ts: str | None
    thread_ts: str | None


type _Target = _NotionTarget | _GitHubTarget | _SlackTarget

_CACHE: dict[tuple[str, str], tuple[float, str, LinkTitleSource]] = {}


class _QuietReach(Reach):
    """A read-only Reach for link-title lookups: tries once with a fresh token, never marks a
    connection needs_reconnect, never records blocked scopes, and never sleeps on rate limits."""

    async def call[T](self, request: Callable[[str], Awaitable[T]]) -> T:
        if self.connection.state == "needs_reconnect":
            raise ProviderError("needs_reconnect", "Connection needs reconnecting.")
        providers = self.using.providers
        token = await providers.token(
            self.provider,
            self.connection.id,
            now=self.now(),
            in_logs=self.connection.in_logs,
            refused=None,
        )
        try:
            return await request(token)
        except ProviderError as error:
            if error.kind != "token_refused":
                raise
            refreshed = await providers.token(
                self.provider,
                self.connection.id,
                now=self.now(),
                in_logs=self.connection.in_logs,
                refused=token,
            )
            return await request(refreshed)


def _quiet(reach: Reach) -> _QuietReach:
    return _QuietReach(reach.connection, reach.provider, reach.using, reach.clients)


def _normalize_uuid(raw: str) -> str | None:
    try:
        return str(UUID(raw))
    except ValueError:
        return None


def _parse_notion(url: str, host: str, path: str, query: str) -> _NotionTarget | None:
    if host not in {"notion.so", "www.notion.so"} and not host.endswith(".notion.site"):
        return None
    peek = parse_qs(query).get("p", [None])[0]
    if peek and (page_id := _normalize_uuid(peek.strip())):
        return _NotionTarget(url, page_id)
    segments = [segment for segment in path.split("/") if segment]
    if not segments:
        return None
    tail = segments[-1]
    match = _NOTION_UUID.search(tail) or _NOTION_HEX32.search(tail)
    if not match or not (page_id := _normalize_uuid(match.group(1))):
        return None
    return _NotionTarget(url, page_id)


def _parse_github(url: str, host: str, path: str) -> _GitHubTarget | None:
    if host not in {"github.com", "www.github.com"}:
        return None
    match = _GITHUB_ISSUE.fullmatch(path)
    if not match:
        return None
    owner, repo, number = match.group(1), match.group(2), match.group(3)
    if owner in {".", ".."} or repo in {".", ".."}:
        return None
    return _GitHubTarget(url, owner, repo, number)


def _parse_slack(url: str, host: str, path: str) -> _SlackTarget | None:
    if not host.endswith(".slack.com"):
        return None
    if parsed := message_link(url):
        return _SlackTarget(
            url, parsed.address.lower(), parsed.channel_id, parsed.ts, parsed.thread_ts
        )
    match = _SLACK_CHANNEL.fullmatch(path)
    if match and is_channel_id(match.group(1)):
        return _SlackTarget(url, host, match.group(1), None, None)
    return None


def _parse(url: str) -> _Target | None:
    parts = urlsplit(url.strip())
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None
    host = parts.hostname.lower()
    return (
        _parse_notion(url, host, parts.path, parts.query)
        or _parse_github(url, host, parts.path)
        or _parse_slack(url, host, parts.path)
    )


def _cached(connection_id: str, url: str, now: float) -> LinkTitle | None:
    entry = _CACHE.get((connection_id, url))
    if entry is None:
        return None
    stored_at, title, source = entry
    if not (0.0 <= now - stored_at < _CACHE_TTL_SECONDS):
        _CACHE.pop((connection_id, url), None)
        return None
    return LinkTitle(url=url, title=title, source=source)


def _remember(connection_id: str, item: LinkTitle, now: float) -> None:
    key = (connection_id, item.url)
    _CACHE.pop(key, None)
    _CACHE[key] = (now, item.title, item.source)
    while len(_CACHE) > _CACHE_MAX:
        del _CACHE[next(iter(_CACHE))]


def _workspace_host(address: str) -> str:
    return address.strip().lower().removeprefix("https://").removeprefix("http://").rstrip("/")


def _first_line(text: str) -> str:
    for line in text.splitlines():
        cleaned = " ".join(line.split())
        if cleaned:
            if len(cleaned) > _SNIPPET_LIMIT:
                return cleaned[: _SNIPPET_LIMIT - 1].rstrip() + "…"
            return cleaned
    return ""


async def _resolve_notion(
    target: _NotionTarget, reaches: list[Reach], now: float
) -> LinkTitle | None:
    for reach in reaches:
        if hit := _cached(reach.connection.id, target.url, now):
            return hit
        try:
            quiet = _quiet(reach)
            title = (await quiet.notion().title(quiet, target.page_id)).strip()
        except (ProviderError, httpx.HTTPError):
            continue
        if title:
            item = LinkTitle(url=target.url, title=title, source="notion")
            _remember(reach.connection.id, item, now)
            return item
    return None


async def _resolve_github(
    target: _GitHubTarget, reaches: list[Reach], now: float
) -> LinkTitle | None:
    owner = quote(target.owner, safe="")
    repo = quote(target.repo, safe="")
    for reach in reaches:
        if hit := _cached(reach.connection.id, target.url, now):
            return hit
        quiet = _quiet(reach)
        try:
            selected = set(github_store.selected(reach.using.database, reach.connection.id))
            if selected:
                repo_info = json_object(
                    await github.request(quiet, "GET", f"/repos/{owner}/{repo}")
                )
                if repo_info.get("id") not in selected:
                    continue
            issue = json_object(
                await github.request(quiet, "GET", f"/repos/{owner}/{repo}/issues/{target.number}")
            )
        except (ProviderError, httpx.HTTPError):
            continue
        raw_title = issue.get("title")
        title = raw_title.strip() if isinstance(raw_title, str) else ""
        if title:
            item = LinkTitle(url=target.url, title=f"{title} (#{target.number})", source="github")
            _remember(reach.connection.id, item, now)
            return item
    return None


async def _resolve_slack(
    target: _SlackTarget, reaches: list[Reach], now: float
) -> LinkTitle | None:
    matching = [
        reach
        for reach in reaches
        if _workspace_host(reach.connection.workspace_address) == target.host
    ]
    for reach in matching:
        if hit := _cached(reach.connection.id, target.url, now):
            return hit
        quiet = _quiet(reach)
        try:
            if target.ts is not None:
                thread = (
                    target.thread_ts if target.thread_ts and target.thread_ts != target.ts else None
                )
                label, message = await slack_conversations.one_message(
                    quiet, target.channel_id, target.ts, thread_ts=thread
                )
                snippet = _first_line(message.text) if message else ""
                title = f"{label}: {snippet}" if snippet else f"Message in {label}"
            else:
                channel = await quiet.slack().channel(quiet, target.channel_id)
                if channel.kind == "channel" and channel.name:
                    title = f"#{channel.name}"
                else:
                    directory = Directory(quiet, quiet.slack())
                    await directory.learn([channel], (), ())
                    title = directory.place(channel)
        except (ProviderError, httpx.HTTPError):
            continue
        if title:
            item = LinkTitle(url=target.url, title=title, source="slack")
            _remember(reach.connection.id, item, now)
            return item
    return None


async def _resolve_one(
    target: _Target,
    notion_reaches: list[Reach],
    github_reaches: list[Reach],
    slack_reaches: list[Reach],
    now: float,
) -> LinkTitle | None:
    try:
        async with asyncio.timeout(_LOOKUP_TIMEOUT_SECONDS):
            match target:
                case _NotionTarget():
                    return await _resolve_notion(target, notion_reaches, now)
                case _GitHubTarget():
                    return await _resolve_github(target, github_reaches, now)
                case _SlackTarget():
                    return await _resolve_slack(target, slack_reaches, now)
    except TimeoutError:
        return None


async def titles(connection: RpcConnection, params: LinkTitlesParams) -> LinkTitlesResult:
    """Resolve readable titles for private Notion, GitHub, and Slack URLs using connected
    accounts."""
    targets = [parsed for url in dict.fromkeys(params.urls) if (parsed := _parse(url)) is not None]
    if not targets:
        return LinkTitlesResult(titles=[])
    using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
    notion_reaches = (
        reachable(using, "notion") if any(isinstance(t, _NotionTarget) for t in targets) else []
    )
    github_reaches = (
        reachable(using, "repositories")
        if any(isinstance(t, _GitHubTarget) for t in targets)
        else []
    )
    slack_reaches = (
        reachable(using, "slack") if any(isinstance(t, _SlackTarget) for t in targets) else []
    )
    now = connection.now()
    resolved = await asyncio.gather(
        *(
            _resolve_one(target, notion_reaches, github_reaches, slack_reaches, now)
            for target in targets
        )
    )
    return LinkTitlesResult(titles=[item for item in resolved if item is not None])


LINK_TITLE_ANSWERS = (
    rpc(
        "links.titles",
        titles,
        (
            "Resolve titles for private Notion, GitHub, and Slack links using the user's "
            "connected accounts. Non-matching, unconnected, or unreachable URLs are omitted."
        ),
    ),
)
