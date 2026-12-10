"""Web search and page reading on the user's own key, for each cloud provider Settings › Search
lists (`atlas.web_providers`): a search answers as Tavily's does (`tavily.SearchEvidence`), a page
read as Tavily's pages (`tavily.Page`), and `check` is the Test a key gets before Atlas relies on
it. Tavily and Perplexity go through their clients (`tavily`, `perplexity_search`); Exa, Brave
Search and Firecrawl are called here, each by its documented API. Every refusal is a `WebError` in
the user's words, naming the provider and Settings › Search, never "Atlas's server": the key is
theirs."""

import asyncio
import hashlib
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
_CACHE_TTL = 20 * 60
_CACHE_MAX = 256
_EXA_PAGE_CHARS = 32_000
_SEARCH_CACHE: dict[tuple[object, ...], tuple[float, SearchEvidence]] = {}
_PAGE_CACHE: dict[tuple[str, str, str], tuple[float, Page]] = {}
_shared_client: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


def clear_caches() -> None:
    """Clear in-process BYOK search and page-read caches."""
    _SEARCH_CACHE.clear()
    _PAGE_CACHE.clear()


@asynccontextmanager
async def _http_client() -> AsyncGenerator[httpx.AsyncClient]:
    """Reuse a shared AsyncClient on the running loop in production; use a scoped client when a
    test supplies a custom transport."""
    global _shared_client
    custom = transport()
    if custom is not None:
        async with httpx.AsyncClient(timeout=_TIMEOUT, transport=custom) as client:
            yield client
        return
    loop = asyncio.get_running_loop()
    if _shared_client is None or _shared_client[0] is not loop or _shared_client[1].is_closed:
        _shared_client = (loop, httpx.AsyncClient(timeout=_TIMEOUT))
    yield _shared_client[1]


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


def _key_tag(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _norm_url(url: str) -> str:
    return url.rstrip("/")


async def search(
    provider: WebProvider,
    key: str,
    query: str,
    *,
    limit: int,
    time_range: TimeRange | None,
    now: datetime,
    news: bool = False,
    pictures: bool = False,
    fresh: bool = False,
) -> SearchEvidence:
    """The results of one search on the user's key, best first (cached 20 minutes unless fresh)."""
    cache_key = (provider.id, _key_tag(key), query, limit, time_range, news, pictures)
    stamp = now.timestamp()
    if not fresh and (cached := _SEARCH_CACHE.get(cache_key)) is not None:
        saved_at, evidence = cached
        if 0 <= stamp - saved_at < _CACHE_TTL:
            return evidence
    pics: list[Any] = []
    match provider.id:
        case "tavily":
            async with _tavily(key) as tavily:
                ev = await _reworded(
                    provider,
                    tavily.search_evidence(
                        query,
                        limit=limit,
                        time_range=time_range,
                        news=news,
                        fresh=fresh,
                        pictures=pictures,
                    ),
                )
                found = list(ev.results)
                pics = list(ev.pictures)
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
    result = SearchEvidence(
        found, now.isoformat(), usage=dict(_THEIRS), pictures=pics, provider=provider.name
    )
    _SEARCH_CACHE[cache_key] = (stamp, result)
    while len(_SEARCH_CACHE) > _CACHE_MAX:
        del _SEARCH_CACHE[next(iter(_SEARCH_CACHE))]
    return result


async def read(
    provider: WebProvider, key: str, urls: list[str], *, now: datetime, fresh: bool = False
) -> list[Page]:
    """Each page's text as Markdown on the user's key, in the order asked, or why the provider
    couldn't read it. Raises WebError when it refuses the whole request."""
    stamp = now.timestamp()
    tag = _key_tag(key)
    cached_pages: dict[str, Page] = {}
    missing: list[str] = []
    for url in urls:
        ck = (provider.id, tag, _norm_url(url))
        hit = None if fresh else _PAGE_CACHE.get(ck)
        if hit is not None and 0 <= stamp - hit[0] < _CACHE_TTL:
            cached_pages[url] = hit[1]
        else:
            missing.append(url)
    fetched: dict[str, Page] = {}
    if missing:
        match provider.id:
            case "tavily":
                async with _tavily(key) as tavily:
                    pages = await _reworded(provider, tavily.extract(missing, fresh=fresh))
            case "exa":
                pages = await _exa_read(provider, key, missing, now)
            case "firecrawl":
                pages = list(
                    await asyncio.gather(
                        *(_firecrawl_read(provider, key, url, now) for url in missing)
                    )
                )
            case "perplexity" | "brave" | "free":
                raise ValueError(f"{provider.name} doesn't read pages on a key.")
        for req_url, page in zip(missing, pages, strict=True):
            named = Page(page.url, page.text, page.error, page.observed_at, provider=provider.name)
            fetched[req_url] = named
            if named.text is not None:
                _PAGE_CACHE[(provider.id, tag, _norm_url(req_url))] = (stamp, named)
                while len(_PAGE_CACHE) > _CACHE_MAX:
                    del _PAGE_CACHE[next(iter(_PAGE_CACHE))]
    return [cached_pages[url] if url in cached_pages else fetched[url] for url in urls]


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
                await search(provider, key, "Atlas", limit=1, time_range=None, now=now, fresh=True)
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
            words = str(error).replace("Atlas's web search", provider.name)
            raise WebError(words, retryable=error.retryable, status=None) from None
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
        provider,
        key,
        "POST",
        "https://api.exa.ai/contents",
        json={"urls": urls, "text": {"maxCharacters": _EXA_PAGE_CHARS}},
    )
    texts = {
        _norm_url(str(each.get("url") or each.get("id") or "")): str(each.get("text") or "")
        for each in json_objects(answer.get("results"))
    }
    failed = {
        _norm_url(str(each.get("id") or "")): str(
            json_object(each.get("error")).get("tag") or "failed"
        )
        for each in json_objects(answer.get("statuses"))
        if each.get("status") == "error"
    }
    observed = now.isoformat()
    return [
        Page(url, text=text, observed_at=observed)
        if (text := texts.get(_norm_url(url)))
        else Page(
            url, error=f"{provider.name} couldn't read it: {failed.get(_norm_url(url), 'no text')}"
        )
        for url in urls
    ]


async def _brave_search(
    provider: WebProvider, key: str, query: str, limit: int, time_range: TimeRange | None
) -> list[Found]:
    params: dict[str, str | int] = {"q": query, "count": min(limit, 20), "result_filter": "web"}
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
    async with _http_client() as http:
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
