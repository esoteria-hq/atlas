"""Perplexity's Monitor API, which a routine's web watch reads a topic across the web through: a
monitor searches the web for a query and reports only what it hadn't found before. Atlas drives
every run itself (create, resume, run now, wait for the run, pause), so a monitor sits paused
between a routine's runs, where it runs nothing and costs nothing
(docs/adr/2026-10-11-xquik-remote-monitors-require-a-provider-total-charge-cap.md). Every refusal
is a `WebError` whose message says what happened; `retryable` when trying later may get past it."""

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, cast

import httpx

from atlas import config
from atlas.authority import check_research
from atlas.integrations.bounded_http import response as bounded_response
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object, json_objects
from atlas.integrations.tavily import WebError

KEY_NAME = "PERPLEXITY_API_KEY"
BASE_URL = "https://api.perplexity.ai"
_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# How often a run is asked whether it finished, and how many times before Atlas leaves it to the
# routine's next try: about two minutes.
POLL_SECONDS = 2.0
MOST_POLLS = 60
# A monitor needs a schedule and starts active; Atlas pauses it straight after each run it asks
# for, so this, the longest Perplexity takes, is only what a monitor Atlas lost track of between
# its resume and its pause would do.
_INTERVAL = "31d"
_FINISHED = frozenset({"succeeded", "failed", "skipped"})
# A page of a monitor's runs (Perplexity's most), and how many pages back findings are looked for.
_PAGE_RUNS = 100
_PAGES = 10


@dataclass(frozen=True)
class Search:
    """What a monitor searches the web for: `query`, what counts as worth reporting
    (`looking_for`, Perplexity's goal), and the only sites to look on when any (`domains`)."""

    query: str
    looking_for: str = ""
    domains: tuple[str, ...] = ()


@dataclass(frozen=True)
class Finding:
    """One search result a monitor's run turned up that it hadn't before."""

    id: str
    url: str
    title: str
    snippet: str
    published_at: str | None
    confidence: float | None


@dataclass(frozen=True)
class MonitorRun:
    """One run of a monitor: its status (queued, running, succeeded, failed or skipped; another
    is read as not finished), what it found, and, when it failed or was skipped, why."""

    id: str
    status: str
    findings: tuple[Finding, ...] = ()
    problem: str = ""

    @property
    def finished(self) -> bool:
        return self.status in _FINISHED


class WebMonitors:
    """Perplexity's monitors, with the server's key. `wait` is how Atlas waits between asking
    whether a run finished; tests pass one that doesn't sleep."""

    def __init__(
        self,
        key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        wait: Callable[[float], Awaitable[None]] = asyncio.sleep,  # noqa: TID251 - a default tests replace
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            timeout=_TIMEOUT,
            transport=transport,
            headers={"Authorization": f"Bearer {key}"},
        )
        self._wait = wait

    async def create(
        self, search: Search, *, name: str, once: str, metadata: dict[str, str]
    ) -> str:
        """A new monitor's id. `once` is the request's idempotency key: asked again with it, the
        monitor made the first time comes back."""
        target: dict[str, Any] = {"type": "search", "query": search.query}
        if search.domains:
            target["filters"] = {"include_domains": list(search.domains)}
        body: dict[str, Any] = {
            "name": name,
            "targets": [target],
            "schedule": {"type": "interval", "interval": _INTERVAL},
            "metadata": metadata,
        }
        if search.looking_for:
            body["goal"] = search.looking_for
        answer = await self._send("POST", "/v1/monitors", body, headers={"Idempotency-Key": once})
        monitor = str(answer.get("id") or "")
        if not monitor:
            raise WebError(_UNREADABLE)
        return monitor

    async def resume(self, monitor: str) -> None:
        """Switch the monitor on; one already on is left as it is. MonitorGone when Perplexity
        no longer has it."""
        try:
            await self._send("POST", f"/v1/monitors/{monitor}/resume")
        except _Refused as refused:
            if refused.status == 404:
                raise MonitorGone(str(refused)) from None
            if refused.code != "invalid_state":
                raise

    async def pause(self, monitor: str) -> None:
        """Switch the monitor off; a run under way finishes. Not fenced by the run's authority,
        so a run that lost it still leaves its monitor paused."""
        await self._send("POST", f"/v1/monitors/{monitor}/pause", guarded=False)

    async def delete(self, monitor: str) -> None:
        """Delete the monitor; one already gone is fine."""
        try:
            await self._send("DELETE", f"/v1/monitors/{monitor}", guarded=False)
        except _Refused as refused:
            if refused.status != 404:
                raise

    async def run_now(self, monitor: str) -> str:
        """Start a run of the monitor now; its id. A run already under way is the one returned."""
        try:
            answer = await self._send("POST", f"/v1/monitors/{monitor}/run")
        except _Refused as refused:
            under_way = str(refused.said.get("current_run_id") or "")
            if refused.code != "run_in_progress" or not under_way:
                raise
            return under_way
        run = str(answer.get("id") or "")
        if not run:
            raise WebError(_UNREADABLE)
        return run

    async def finished(self, monitor: str, run: str) -> MonitorRun:
        """The run once it finished, asked every `POLL_SECONDS`; a retryable WebError when it
        hasn't after `MOST_POLLS` looks."""
        for poll in range(MOST_POLLS):
            if poll:
                await self._wait(POLL_SECONDS)
            found = _run(await self._send("GET", f"/v1/monitors/{monitor}/runs/{run}"))
            if found.finished:
                return found
        raise WebError(
            "Atlas's web watch didn't finish its search in time. It looks again later.",
            retryable=True,
        )

    async def newest_findings(self, monitor: str, *, most: int) -> list[Finding]:
        """The newest `most` findings of the monitor's succeeded runs, newest first, looking back
        through `_PAGES` pages of its runs at most, so findings stay in view however many runs
        since found nothing."""
        found: list[Finding] = []
        after: str | None = None
        for _ in range(_PAGES):
            params: dict[str, Any] = {"limit": _PAGE_RUNS, **({"after": after} if after else {})}
            answer = await self._send("GET", f"/v1/monitors/{monitor}/runs", params=params)
            runs = [_run(each) for each in json_objects(answer.get("data"))]
            found += [f for run in runs if run.status == "succeeded" for f in run.findings]
            if len(found) >= most or not runs or answer.get("has_more") is not True:
                break
            after = runs[-1].id
        return found[:most]

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _send(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        guarded: bool = True,
    ) -> dict[str, Any]:
        """The request's answer, sent again after the wait Perplexity asks while it says the
        request came too soon (429, which did nothing), at most `_TOO_SOON_TRIES` times."""
        for tried in range(1, _TOO_SOON_TRIES + 1):
            try:
                return await self._send_once(
                    method, path, body, headers=headers, params=params, guarded=guarded
                )
            except _Refused as refused:
                if refused.status != 429 or tried == _TOO_SOON_TRIES:
                    raise
                await self._wait(refused.retry_after)
        raise AssertionError("unreachable")

    async def _send_once(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None,
        *,
        headers: dict[str, str] | None,
        params: dict[str, Any] | None,
        guarded: bool,
    ) -> dict[str, Any]:
        try:
            if guarded:
                check_research()
            async with asyncio.timeout(35):
                response = await bounded_response(
                    self._http,
                    self._http.build_request(
                        method, path, json=body, headers=headers, params=params
                    ),
                )
        except (httpx.TimeoutException, TimeoutError):
            raise WebError(
                "Atlas's web watch didn't answer in time. It looks again later.", retryable=True
            ) from None
        except ProviderError as error:
            raise WebError(str(error)) from None
        except httpx.HTTPError:
            raise WebError(
                "Atlas couldn't reach its web watch. It looks again later.", retryable=True
            ) from None
        try:
            answer: object = response.json()
        except ValueError:
            answer = {}
        shape = json_object(answer)
        if response.status_code >= 400:
            raise _refused(response, json_object(shape.get("error")))
        return shape


# How many times a request Perplexity says came too soon is sent, and the longest Atlas waits
# between, whatever its Retry-After asks: its entry tier takes one monitor request a second.
_TOO_SOON_TRIES = 5
_LONGEST_WAIT = 30.0

_UNREADABLE = "Atlas couldn't read its web watch's answer. It looks again later."


class MonitorGone(WebError):
    """Perplexity has no monitor by that id: deleted on its side, or never this account's."""


class _Refused(WebError):
    """Perplexity's refusal, in words for the run, with its status and what it said: its reason
    (`invalid_state`, `run_in_progress`, `quota_exceeded`) is the error's `type`, and its `code`
    is the status again."""

    def __init__(self, words: str, status: int, said: dict[str, Any], *, retryable: bool) -> None:
        super().__init__(words, retryable=retryable)
        self.status = status
        self.said = said
        self.code = str(said.get("type") or "")
        self.retry_after = 1.0


def _refused(response: httpx.Response, said: dict[str, Any]) -> _Refused:
    status, code = response.status_code, str(said.get("type") or "")
    match status:
        case 401 | 403:
            words = (
                "Atlas's web watch refused its key, so watching the web is off until it's fixed "
                "on Atlas's server."
            )
        case 402:
            words = "Atlas's web watch has used all its credits; that's on Atlas's side."
        case 409 if code == "quota_exceeded":
            words = "Atlas's web watch is at its limit of monitors just now. It looks again later."
        case 429:
            words = "Atlas is checking the web too often. It looks again later."
        case 400 | 422:
            words = "The web watch refused this search: check its words and sites."
        case _:
            words = f"Atlas's web watch had a problem (HTTP {status}). It looks again later."
    retryable = status == 429 or status >= 500 or code == "quota_exceeded"
    refused = _Refused(words, status, said, retryable=retryable)
    with suppress(ValueError):
        refused.retry_after = min(
            _LONGEST_WAIT, max(1.0, float(response.headers.get("Retry-After", "1")))
        )
    return refused


def _run(answer: dict[str, Any]) -> MonitorRun:
    error = json_object(answer.get("error"))
    return MonitorRun(
        id=str(answer.get("id") or ""),
        status=str(answer.get("status") or ""),
        findings=tuple(
            _finding(change)
            for change in json_objects(answer.get("changes"))
            if change.get("type", "search_result") == "search_result"
        ),
        problem=str(error.get("message") or error.get("skip_reason") or error.get("code") or ""),
    )


def _finding(change: dict[str, Any]) -> Finding:
    published, confidence = change.get("published_at"), change.get("confidence")
    return Finding(
        id=str(change.get("id") or ""),
        url=str(change.get("url") or ""),
        title=str(change.get("title") or ""),
        snippet=str(change.get("snippet") or ""),
        published_at=str(published) if published else None,
        confidence=float(cast(float, confidence))
        if isinstance(confidence, (int, float)) and not isinstance(confidence, bool)
        else None,
    )


def web_monitors_from_config() -> WebMonitors | None:
    """Perplexity's monitors with the server's key; None without one."""
    key = config.secret(KEY_NAME)
    return WebMonitors(key) if key else None
