"""Atlas's one web object: Tavily's search and extract APIs, pages' text read on Tavily's
machines, so the server never opens a stranger's page
(docs/adr/2026-10-10-web-search-through-tavily-not-openai.md), and, with a Perplexity key,
Perplexity's search for every search without pictures
(docs/adr/2026-11-25-web-search-comes-from-perplexity-pages-and-pictures-from-tavily.md).

A search or a page Tavily answered is reused for 20 minutes; monitors request fresh extraction
to compare each scheduled observation. A page it could not read is asked for again.
Every refusal is a `WebError` whose message tells the model what happened.
"""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal, cast

import httpx

from atlas import config
from atlas.authority import check_research
from atlas.integrations.bounded_http import response as bounded_response
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_list, json_object, json_objects

if TYPE_CHECKING:
    from atlas.integrations.perplexity_search import PerplexitySearch

_log = logging.getLogger(__name__)

KEY_NAME = "TAVILY_API_KEY"
BASE_URL = "https://api.tavily.com"
REUSE_FOR = timedelta(minutes=20)
# Tavily stops reading a page after this many seconds; the request itself waits a little longer.
_PAGE_SECONDS = 20
_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# The most answers kept for reuse; the oldest goes first.
_KEPT = 256

type TimeRange = Literal["day", "week", "month", "year"]


class WebError(Exception):
    """Tavily, Perplexity's search (`perplexity_search`) or its monitors (`perplexity_monitors`)
    refused or didn't answer; the message says so in words for the model, which a failed step
    also shows the user, so it calls Tavily and Perplexity's search "Atlas's web search" and the
    monitors "Atlas's web watch"."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class WebAdmission:
    settle: Callable[[float | None], None]
    rate_usd: float
    rate_date: str


@dataclass(frozen=True)
class Found:
    """One search result: the page's title, address and the passage that matched."""

    title: str
    url: str
    snippet: str
    published: str | None = None


@dataclass(frozen=True)
class FoundPicture:
    """A picture a search found: its address, what it shows as Tavily describes it, and the page
    it is on when Tavily names one (for attribution)."""

    url: str
    description: str = ""
    page: str | None = None


@dataclass(frozen=True)
class Page:
    """One page asked for: its text, or why Tavily couldn't read it."""

    url: str
    text: str | None = None
    error: str | None = None
    observed_at: str | None = None
    cached: bool = False
    usage: dict[str, Any] = field(default_factory=dict[str, Any])

    def metadata(self) -> dict[str, Any]:
        return {
            "provider": "Tavily",
            "evidence_type": "extracted_text" if self.text is not None else "unreadable",
            "observed_at": self.observed_at,
            "cached": self.cached,
            "usage": {**self.usage, "new_request": not self.cached},
        }


@dataclass(frozen=True)
class SearchEvidence:
    """Results with their original observation and charge receipt, including reuse."""

    results: list[Found]
    observed_at: str
    cached: bool = False
    usage: dict[str, Any] = field(default_factory=dict[str, Any])
    pictures: list[FoundPicture] = field(default_factory=list[FoundPicture])
    provider: Literal["Tavily", "Perplexity"] = "Tavily"

    def metadata(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "evidence_type": "search_snippets",
            "observed_at": self.observed_at,
            "cached": self.cached,
            "cached_at": self.observed_at if self.cached else None,
            "usage": {**self.usage, "new_request": not self.cached},
        }


class Tavily:
    """Web search and page reading through Tavily, with the server's key; with a `searcher`, a
    search without pictures goes to it instead, under the same cache, and to Tavily when the
    searcher refuses or can't be reached."""

    def __init__(
        self,
        key: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        searcher: PerplexitySearch | None = None,
    ) -> None:
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            timeout=_TIMEOUT,
            transport=transport,
            headers={"Authorization": f"Bearer {key}"},
        )
        self._clock = clock
        self.searcher = searcher
        self._account: Callable[[int], WebAdmission] | None = None
        self._searches: dict[tuple[object, ...], tuple[datetime, SearchEvidence]] = {}
        self._pages: dict[str, tuple[datetime, Page]] = {}
        # Every picture address a search found, which `found_picture` answers.
        self._pictures: set[str] = set()

    async def search(
        self, query: str, *, limit: int, time_range: TimeRange | None = None, news: bool = False
    ) -> list[Found]:
        """Compatibility search; evidence-aware callers use search_evidence."""
        return (
            await self.search_evidence(query, limit=limit, time_range=time_range, news=news)
        ).results

    async def search_evidence(
        self,
        query: str,
        *,
        limit: int,
        time_range: TimeRange | None = None,
        news: bool = False,
        fresh: bool = False,
        pictures: bool = False,
    ) -> SearchEvidence:
        """Keep publication dates separate from observation; fresh skips cached answers. With
        `pictures`, Tavily's images for the query come too, each with its description and, when
        a result carries it, its page."""
        key = (" ".join(query.lower().split()), limit, time_range, news, pictures)
        if not fresh and (kept := _fresh(self._searches.get(key), self._clock())) is not None:
            return replace(kept, cached=True)
        if self.searcher is not None and not pictures:
            try:
                searched = await self.searcher.search(query, limit=limit, time_range=time_range)
            except WebError as refused:
                # Out of credits, busy or down: Tavily answers, so search never rests on one
                # provider.
                _log.warning("Perplexity's search failed, so Tavily answers: %s", refused)
            else:
                observed = self._clock()
                evidence = SearchEvidence(
                    searched.results,
                    observed.isoformat(),
                    usage=searched.usage,
                    provider="Perplexity",
                )
                _keep(self._searches, key, (observed, evidence))
                return evidence
        body: dict[str, Any] = {
            "query": query,
            "max_results": limit,
            "search_depth": "basic",
            "include_answer": False,
            "include_raw_content": False,
            "include_images": pictures,
            **({"include_image_descriptions": True} if pictures else {}),
        }
        if news:
            body["topic"] = "news"
        if time_range is not None:
            body["time_range"] = time_range
        answer = await self._post("/search", body)
        found = [_found(result) for result in json_objects(answer.get("results"))]
        observed = self._clock()
        evidence = SearchEvidence(
            found,
            observed.isoformat(),
            usage=answer["atlas_usage"],
            pictures=_pictures(answer) if pictures else [],
        )
        self._pictures.update(picture.url for picture in evidence.pictures)
        _keep(self._searches, key, (observed, evidence))
        return evidence

    def found_picture(self, url: str) -> bool:
        """Whether a search here found a picture at `url`."""
        return url in self._pictures

    async def extract(self, urls: list[str], *, fresh: bool = False) -> list[Page]:
        """Each page's text as markdown, in the order asked, or why Tavily couldn't read it.
        Raises WebError when Tavily refuses the whole request."""
        now = self._clock()
        kept = (
            {}
            if fresh
            else {
                url: replace(page, cached=True)
                for url in urls
                if (page := _fresh(self._pages.get(url), now))
            }
        )
        asked = [url for url in urls if url not in kept]
        if asked:
            answer = await self._post(
                "/extract",
                {
                    "urls": asked,
                    "extract_depth": "basic",
                    "format": "markdown",
                    "include_images": False,
                    "timeout": _PAGE_SECONDS,
                },
            )
            read = _read(answer)
            for url in asked:
                page = read.get(_same(url)) or Page(
                    url, error="The web search didn't return this page."
                )
                page = Page(
                    url,
                    page.text,
                    page.error,
                    self._clock().isoformat(),
                    usage=answer["atlas_usage"],
                )
                kept[url] = page
                if page.text is not None:
                    _keep(self._pages, url, (now, page))
        return [kept[url] for url in urls]

    async def aclose(self) -> None:
        await self._http.aclose()
        if self.searcher is not None:
            await self.searcher.aclose()

    def account(self, admission: Callable[[int], WebAdmission]) -> None:
        self._account = admission

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        credits = 1 if path == "/search" else max(1, (len(body.get("urls", [])) + 4) // 5)
        policy = config.execution_policy()
        admission = self._account(credits) if self._account else None
        rate_usd = admission.rate_usd if admission else policy.tavily_credit_usd
        rate_date = admission.rate_date if admission else policy.tavily_credit_date
        used: float | None = None
        try:
            answer = await self._request(path, {**body, "include_usage": True})
            usage = answer.get("usage")
            count = cast(dict[str, Any], usage).get("credits") if isinstance(usage, dict) else None
            used = (
                float(count)
                if isinstance(count, (int, float))
                and not isinstance(count, bool)
                and math.isfinite(count)
                and 0 <= count <= credits
                else None
            )
            answer["atlas_usage"] = {
                "unit": "credit",
                "reserved_units": credits,
                "actual_units": used,
                "status": "known" if used is not None else "uncertain",
                "rate_usd": rate_usd,
                "rate_date": rate_date,
                "estimated_usd": credits * rate_usd,
                "actual_usd": used * rate_usd if used is not None else None,
            }
            return answer
        finally:
            if admission:
                admission.settle(used)

    async def _request(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        try:
            check_research()
            async with asyncio.timeout(30):
                response = await bounded_response(
                    self._http, self._http.build_request("POST", path, json=body)
                )
        except (httpx.TimeoutException, TimeoutError):
            raise WebError(
                "Atlas's web search didn't answer in time. Try again in a moment.", retryable=True
            ) from None
        except ProviderError as error:
            raise WebError(str(error)) from None
        except httpx.HTTPError:
            raise WebError(
                "Atlas couldn't reach its web search. Try again in a moment.", retryable=True
            ) from None
        if response.status_code != 200:
            raise WebError(
                _refusal(response),
                retryable=response.status_code in {408, 429} or response.status_code >= 500,
            )
        try:
            answer: object = response.json()
        except ValueError:
            raise WebError(_UNREADABLE) from None
        if not isinstance(answer, dict):
            raise WebError(_UNREADABLE)
        return cast(dict[str, Any], answer)


_UNREADABLE = "Atlas couldn't read its web search's answer. Try again in a moment."


def web_search_configured() -> bool:
    """Whether the server has a Tavily key, so the web tools are offered. A Perplexity key alone
    offers no web search: WebFetch and pictures still need Tavily."""
    return config.secret(KEY_NAME) is not None


def tavily_from_config() -> Tavily | None:
    """Tavily with the server's key, searching through Perplexity when the server has its key
    too; None without a Tavily key."""
    # Imported here: perplexity_search imports this module's WebError and Found.
    from atlas.integrations.perplexity_search import perplexity_search_from_config

    key = config.secret(KEY_NAME)
    return Tavily(key, searcher=perplexity_search_from_config()) if key else None


def _refusal(response: httpx.Response) -> str:
    match response.status_code:
        case 401 | 403:
            return (
                "Atlas's web search refused its key, so web search is off until it's fixed on "
                "Atlas's server. Tell the user that's on Atlas's side."
            )
        case 429:
            return "Atlas is searching the web too often. Wait a minute, then try again."
        case 432 | 433:
            return (
                "Atlas has used all the web searches its plan allows. Tell the user that's "
                "on Atlas's side, and answer from what you already have."
            )
        case 400 | 422:
            return f"The web search refused the request: {_detail(response)}"
        case status:
            return f"Atlas's web search had a problem (HTTP {status}). Try again in a moment."


def _detail(response: httpx.Response) -> str:
    try:
        answer: object = response.json()
    except ValueError:
        return "check the selected query, time range and public URLs."
    detail = cast(dict[str, Any], answer).get("detail") if isinstance(answer, dict) else answer
    if isinstance(detail, dict):
        detail = cast(dict[str, Any], detail).get("error", detail)
    return (
        str(detail)
        if isinstance(detail, str) and detail in {"query is too long", "invalid time_range"}
        else "check the selected query, time range and public URLs."
    )


def _found(result: dict[str, Any]) -> Found:
    published = result.get("published_date")
    return Found(
        title=str(result.get("title") or ""),
        url=str(result.get("url") or ""),
        snippet=str(result.get("content") or ""),
        published=str(published) if published else None,
    )


def _pictures(answer: dict[str, Any]) -> list[FoundPicture]:
    """The answer's pictures, those on a result's page first (so each names its page), then the
    query's others, each address once. Tavily gives each as {url, description}, or a bare
    address without descriptions."""
    seen: set[str] = set()
    found: list[FoundPicture] = []
    placed = [
        (image, str(result.get("url") or "") or None)
        for result in json_objects(answer.get("results"))
        for image in json_list(result.get("images"))
    ]
    for image, page in [*placed, *((image, None) for image in json_list(answer.get("images")))]:
        shape = json_object(image)
        url = image if isinstance(image, str) else shape.get("url")
        if not isinstance(url, str) or not url.startswith("https://") or url in seen:
            continue
        seen.add(url)
        found.append(FoundPicture(url, str(shape.get("description") or ""), page))
    return found


def _read(answer: dict[str, Any]) -> dict[str, Page]:
    pages: dict[str, Page] = {}
    for result in json_objects(answer.get("results")):
        url = str(result.get("url") or "")
        pages[_same(url)] = Page(url, text=str(result.get("raw_content") or ""))
    for failed in json_objects(answer.get("failed_results")):
        url = str(failed.get("url") or "")
        reason = (
            "Failed to fetch url"
            if failed.get("error") == "Failed to fetch url"
            else "page unavailable"
        )
        pages.setdefault(_same(url), Page(url, error=f"The web search couldn't read it: {reason}"))
    return pages


def _same(url: str) -> str:
    # Tavily may answer for a page with or without its last slash.
    return url.rstrip("/")


def _fresh[T](kept: tuple[datetime, T] | None, now: datetime) -> T | None:
    if kept is None or now - kept[0] >= REUSE_FOR:
        return None
    return kept[1]


def _keep[K, V](store: dict[K, V], key: K, value: V) -> None:
    store.pop(key, None)
    store[key] = value
    while len(store) > _KEPT:
        del store[next(iter(store))]
