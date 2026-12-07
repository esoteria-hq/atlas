"""Web search and page reading on the user's own key, for each cloud provider Settings › Search
lists (`atlas.web_providers`): a search answers as Tavily's does (`tavily.SearchEvidence`), a page
read as Tavily's pages (`tavily.Page`), and `check` is the Test a key gets before Atlas relies on
it. Tavily and Perplexity go through their clients (`tavily`, `perplexity_search`); Exa, Brave
Search and Firecrawl are called here, each by its documented API. Every refusal is a `WebError` in
the user's words, naming the provider and Settings › Search, never "Atlas's server": the key is
theirs."""

import asyncio
import html
import re
import time
from collections.abc import AsyncGenerator, Awaitable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import httpx

from atlas.authority import check_research
from atlas.integrations.bounded_http import response as bounded_response
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object, json_objects
from atlas.integrations.perplexity_search import PerplexitySearch, trimmed
from atlas.integrations.tavily import Found, Page, SearchEvidence, Tavily, TimeRange, WebError
from atlas.web_providers import WebProvider

_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_SECONDS = 30
_DAYS: dict[TimeRange, int] = {"day": 1, "week": 7, "month": 31, "year": 365}
_BRAVE_FRESHNESS: dict[TimeRange, str] = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}
_TAG = re.compile(r"<[^>]+>")
# A search on the user's key costs Atlas nothing; the provider bills the user.
_THEIRS: dict[str, Any] = {
    "unit": "request",
    "reserved_units": 1,
    "actual_units": 1,
    "status": "known",
    "paid_by": "the user's own key",
    "estimated_usd": 0.0,
    "actual_usd": 0.0,
}


@dataclass(frozen=True)
class Checked:
    """What a key's Test found: whether it works, in words for the settings page, and how long
    the provider took to answer."""

    works: bool
    words: str
    seconds: float


def transport() -> httpx.AsyncBaseTransport | None:
    """How the providers are reached: the network. A test stands in its own."""
    return None


def refusal(provider: WebProvider, status: int) -> str:
    """What the model is told when `provider` refused a request on the user's key with
    `status`."""
    name = provider.name
    match status:
        case 401 | 403:
            return (
                f"{name} refused the user's key, so search with it is off until it's fixed. Tell"
                " the user to check their key in Settings › Search."
            )
        case 402 | 432 | 433:
            return (
                f"The user's {name} key has no credits left. Tell the user to add credits or pick"
                " another search in Settings › Search, and answer from what you already have."
            )
        case 429:
            return f"{name} is being asked too often. Wait a minute, then try again."
        case 400 | 422:
            return f"{name} refused the request: check the search words and time range."
        case _:
            return f"{name} had a problem (HTTP {status}). Try again in a moment."


async def search(
    provider: WebProvider,
    key: str,
    query: str,
    *,
    limit: int,
    time_range: TimeRange | None,
    now: datetime,
) -> SearchEvidence:
    """The results of one search on the user's key, best first."""
    match provider.id:
        case "tavily":
            async with _tavily(key) as tavily:
                found = await _reworded(
                    provider, tavily.search(query, limit=limit, time_range=time_range)
                )
        case "perplexity":
            searcher = PerplexitySearch(key, transport=transport())
            try:
                found = (
                    await _reworded(
                        provider, searcher.search(query, limit=limit, time_range=time_range)
                    )
                ).results
            finally:
                await searcher.aclose()
        case "exa":
            found = await _exa_search(provider, key, query, limit, time_range, now)
        case "brave":
            found = await _brave_search(provider, key, query, limit, time_range)
        case "firecrawl":
            found = await _firecrawl_search(provider, key, query, limit, time_range)
        case "free":
            raise ValueError("The free search runs in Atlas's Chrome, not on a key.")
    return SearchEvidence(found, now.isoformat(), usage=dict(_THEIRS), provider=provider.name)


async def read(provider: WebProvider, key: str, urls: list[str], *, now: datetime) -> list[Page]:
    """Each page's text as Markdown on the user's key, in the order asked, or why the provider
    couldn't read it. Raises WebError when it refuses the whole request."""
    match provider.id:
        case "tavily":
            async with _tavily(key) as tavily:
                pages = await _reworded(provider, tavily.extract(urls))
        case "exa":
            pages = await _exa_read(provider, key, urls, now)
        case "firecrawl":
            pages = list(
                await asyncio.gather(*(_firecrawl_read(provider, key, url, now) for url in urls))
            )
        case "perplexity" | "brave" | "free":
            raise ValueError(f"{provider.name} doesn't read pages on a key.")
    return [
        Page(page.url, page.text, page.error, page.observed_at, provider=provider.name)
        for page in pages
    ]


async def check(provider: WebProvider, key: str, *, now: datetime) -> Checked:
    """The Test of a key: one free or cheapest request the provider documents (its usage where it
    has one, else a one-result search), timed."""
    start = time.perf_counter()  # real clock: a measured duration
    try:
        match provider.id:
            case "free":
                return Checked(True, "The free search needs no key.", 0.0)
            case "tavily":
                await _ask(provider, key, "GET", "https://api.tavily.com/usage")
            case "firecrawl":
                await _ask(provider, key, "GET", "https://api.firecrawl.dev/v2/team/credit-usage")
            case "perplexity" | "exa" | "brave":
                await search(provider, key, "Atlas", limit=1, time_range=None, now=now)
    except WebError as error:
        took = time.perf_counter() - start  # real clock: a measured duration
        if error.status in (401, 403):
            words = f"{provider.name} refused this key. Copy it again from {provider.key_page}."
        elif error.status in (402, 432, 433):
            words = f"{provider.name} took this key, but it has no credits left."
        else:
            words = f"{provider.name} couldn't be checked: {error}"
        return Checked(False, words, round(took, 2))
    took = round(time.perf_counter() - start, 2)  # real clock: a measured duration
    return Checked(True, f"{provider.name} answered in {took:.1f} s.", took)


@asynccontextmanager
async def _tavily(key: str) -> AsyncGenerator[Tavily]:
    tavily = Tavily(key, transport=transport())
    try:
        yield tavily
    finally:
        await tavily.aclose()


async def _reworded[T](provider: WebProvider, asked: Awaitable[T]) -> T:
    """`asked`'s answer; a refusal Tavily's or Perplexity's client words as Atlas's server's
    said again as the user's key's."""
    try:
        return await asked
    except WebError as error:
        if error.status is None:
            raise
        raise WebError(
            refusal(provider, error.status), retryable=error.retryable, status=error.status
        ) from None


def _since(time_range: TimeRange, now: datetime) -> str:
    return (now - timedelta(days=_DAYS[time_range])).strftime("%Y-%m-%dT%H:%M:%SZ")


async def _exa_search(
    provider: WebProvider,
    key: str,
    query: str,
    limit: int,
    time_range: TimeRange | None,
    now: datetime,
) -> list[Found]:
    body: dict[str, Any] = {
        "query": query,
        "numResults": limit,
        "type": "auto",
        "contents": {"text": {"maxCharacters": 1_500}},
    }
    if time_range is not None:
        body["startPublishedDate"] = _since(time_range, now)
    answer = await _ask(provider, key, "POST", "https://api.exa.ai/search", json=body)
    return [
        Found(
            str(each.get("title") or ""),
            str(each.get("url") or ""),
            trimmed(str(each.get("text") or "")),
            str(each["publishedDate"]) if each.get("publishedDate") else None,
        )
        for each in json_objects(answer.get("results"))
    ]


async def _exa_read(provider: WebProvider, key: str, urls: list[str], now: datetime) -> list[Page]:
    answer = await _ask(
        provider, key, "POST", "https://api.exa.ai/contents", json={"urls": urls, "text": True}
    )
    texts = {
        str(each.get("url") or each.get("id") or ""): str(each.get("text") or "")
        for each in json_objects(answer.get("results"))
    }
    failed = {
        str(each.get("id") or ""): str(json_object(each.get("error")).get("tag") or "failed")
        for each in json_objects(answer.get("statuses"))
        if each.get("status") == "error"
    }
    observed = now.isoformat()
    return [
        Page(url, text=text, observed_at=observed)
        if (text := texts.get(url) or texts.get(url.rstrip("/")))
        else Page(url, error=f"{provider.name} couldn't read it: {failed.get(url, 'no text')}")
        for url in urls
    ]


async def _brave_search(
    provider: WebProvider, key: str, query: str, limit: int, time_range: TimeRange | None
) -> list[Found]:
    params: dict[str, str | int] = {"q": query, "count": min(limit, 20)}
    if time_range is not None:
        params["freshness"] = _BRAVE_FRESHNESS[time_range]
    answer = await _ask(
        provider, key, "GET", "https://api.search.brave.com/res/v1/web/search", params=params
    )
    return [
        Found(
            _plain(each.get("title")),
            str(each.get("url") or ""),
            trimmed(_plain(each.get("description"))),
            str(each["page_age"]) if each.get("page_age") else None,
        )
        for each in json_objects(json_object(answer.get("web")).get("results"))
    ][:limit]


async def _firecrawl_search(
    provider: WebProvider, key: str, query: str, limit: int, time_range: TimeRange | None
) -> list[Found]:
    body: dict[str, Any] = {"query": query, "limit": limit}
    if time_range is not None:
        body["tbs"] = f"qdr:{time_range[0]}"
    answer = await _ask(provider, key, "POST", "https://api.firecrawl.dev/v2/search", json=body)
    data: object = answer.get("data")
    # v2 answers its results by source (`web`); a list is the web's alone.
    results = json_object(data).get("web", data)
    return [
        Found(
            str(each.get("title") or ""),
            str(each.get("url") or ""),
            trimmed(str(each.get("description") or "")),
        )
        for each in json_objects(results)
    ]


async def _firecrawl_read(provider: WebProvider, key: str, url: str, now: datetime) -> Page:
    body = {"url": url, "formats": ["markdown"], "onlyMainContent": True}
    try:
        answer = await _ask(provider, key, "POST", "https://api.firecrawl.dev/v2/scrape", json=body)
    except WebError as error:
        if error.status in (401, 402, 403, 429):
            raise
        return Page(url, error=str(error))
    data = json_object(answer.get("data"))
    markdown = str(data.get("markdown") or "").strip()
    if answer.get("success") is False or not markdown:
        reason = answer.get("error") or json_object(data.get("metadata")).get("error")
        return Page(url, error=f"{provider.name} couldn't read it: {reason or 'no text'}")
    return Page(url, text=markdown, observed_at=now.isoformat())


def _plain(value: object) -> str:
    return html.unescape(_TAG.sub("", str(value or "")))


def _headers(provider: WebProvider, key: str) -> dict[str, str]:
    match provider.id:
        case "exa":
            return {"x-api-key": key}
        case "brave":
            return {"X-Subscription-Token": key, "Accept": "application/json"}
        case _:
            return {"Authorization": f"Bearer {key}"}


async def _ask(
    provider: WebProvider, key: str, method: str, url: str, **request: Any
) -> dict[str, Any]:
    """The provider's JSON answer; a WebError in the user's words when it refuses or can't be
    reached."""
    async with httpx.AsyncClient(timeout=_TIMEOUT, transport=transport()) as http:
        try:
            check_research()
            async with asyncio.timeout(_SECONDS):
                response = await bounded_response(
                    http,
                    http.build_request(method, url, headers=_headers(provider, key), **request),
                )
        except (httpx.TimeoutException, TimeoutError):
            raise WebError(
                f"{provider.name} didn't answer in time. Try again in a moment.", retryable=True
            ) from None
        except ProviderError as error:
            raise WebError(str(error)) from None
        except httpx.HTTPError:
            raise WebError(
                f"Atlas couldn't reach {provider.name}. Try again in a moment.", retryable=True
            ) from None
    status = response.status_code
    # Brave answers a key it doesn't know with 422, its token invalid.
    if provider.id == "brave" and status == 422 and "TOKEN" in response.text:
        status = 401
    if status != 200:
        raise WebError(
            refusal(provider, status), retryable=status == 429 or status >= 500, status=status
        )
    try:
        answer: object = response.json()
    except ValueError:
        raise WebError(f"Atlas couldn't read {provider.name}'s answer.") from None
    if not isinstance(answer, dict):
        raise WebError(f"Atlas couldn't read {provider.name}'s answer.")
    return cast(dict[str, Any], answer)
